import streamlit as st
from authentication import require_login
from access_control import MAX_UPLOAD_BYTES, DAILY_JOB_LIMIT
import pandas as pd
import io
from aws_service import upload_error_message, check_connection, upload_dataset, submit_job, list_jobs, job_details, output_files, read_output, remaining_jobs
from uuid import uuid4
import zipfile
from pathlib import PurePosixPath

st.set_page_config(page_title="RetailFlow Analytics",page_icon="retailflow_logo.png", layout="wide", initial_sidebar_state="expanded")

# Authentication happens before session initialization or any AWS request.
owner = require_login()

if "saved_dataset" not in st.session_state:
    st.session_state.saved_dataset = None
if "saved_operations" not in st.session_state:
    st.session_state.saved_operations = {}
if "upload_version" not in st.session_state:
    st.session_state.upload_version = 0


if "dataset_s3_uri" not in st.session_state:
    st.session_state.dataset_s3_uri = None


@st.cache_data(ttl=30, show_spinner=False)
def cloud_status(owner):
    try:
        return check_connection(owner), ""
    except Exception as exc:
        return False, "The cloud service is temporarily unavailable."


def preview_dataset(raw, extension):
    stream = io.BytesIO(raw)
    if extension == "csv":
        return pd.read_csv(stream, nrows=10)
    if extension == "json":
        try:
            return pd.read_json(stream, lines=True, nrows=10)
        except ValueError:
            stream.seek(0)
            return pd.read_json(stream).head(10)
    import pyarrow.parquet as pq
    batches = pq.ParquetFile(stream).iter_batches(batch_size=10)
    batch = next(batches, None)
    return batch.to_pandas() if batch is not None else pd.DataFrame()


REQUIRED_COLUMNS = ('Invoice', 'StockCode', 'Description', 'Quantity', 'InvoiceDate', 'Price', 'Customer ID', 'Country')
COLUMN_ALIASES = {"InvoiceNo": "Invoice", "UnitPrice": "Price", "CustomerID": "Customer ID"}


def validate_dataset(uploaded):
    if len(uploaded["data"]) > MAX_UPLOAD_BYTES:
        return None, "Files must be 150 MB or smaller."
    if not uploaded["data"]:
        return None, "The uploaded dataset is empty. Please select a valid file."
    extension = uploaded["name"].rsplit(".", 1)[-1].lower()
    if extension not in ("csv", "json", "parquet"):
        return None, "Unsupported dataset format. Use CSV, JSON or Parquet."
    try:
        preview = preview_dataset(uploaded["data"], extension)
    except Exception as exc:
        return None, f"Unable to read the dataset: {exc}"
    if preview.empty:
        return preview, "The uploaded dataset contains no data rows."
    columns = set(preview.columns)
    for alias, canonical in COLUMN_ALIASES.items():
        if alias in columns:
            columns.add(canonical)
    missing = sorted(set(REQUIRED_COLUMNS) - columns)
    if missing:
        return preview, "Missing required retail columns: " + ", ".join(missing)
    return preview, None


def save_dataset(key):
    file = st.session_state.get(key)
    st.session_state.saved_dataset = (
        {"name": file.name, "size": file.size, "data": file.getvalue()}
        if file is not None else None
    )
    st.session_state.dataset_s3_uri = None


def clear_dataset():
    st.session_state.saved_dataset = None
    st.session_state.dataset_s3_uri = None
    st.session_state.upload_version += 1


def save_operation(name, key):
    st.session_state.saved_operations[name] = st.session_state[key]


def operation_checkbox(name):
    key = "operation_" + name
    if key not in st.session_state:
        st.session_state[key] = st.session_state.saved_operations.get(name, False)
    return st.checkbox(name, key=key, on_change=save_operation, args=(name, key))


def display_table(data, use_container_width=True):
    frame = pd.DataFrame(data)
    if frame.empty:
        frame = pd.DataFrame([{column: "—" for column in frame.columns}])
    st.markdown('<div class="retail-table">' + frame.to_html(index=False, escape=True, border=0) + '</div>', unsafe_allow_html=True)


def display_visualizations(raw, extension, light_mode, output_key=""):
    try:
        import plotly.express as px
    except ImportError:
        st.info("Install Plotly to enable interactive visualizations: pip install plotly")
        return
    limit = 5000
    stream = io.BytesIO(raw)
    if extension == "csv":
        frame = pd.read_csv(stream, nrows=limit + 1)
    elif extension == "json":
        try:
            frame = pd.read_json(stream, lines=True, nrows=limit + 1)
        except ValueError:
            stream.seek(0)
            frame = pd.read_json(stream).head(limit + 1)
    else:
        import pyarrow.parquet as pq
        batch = next(pq.ParquetFile(stream).iter_batches(batch_size=limit + 1), None)
        frame = batch.to_pandas() if batch is not None else pd.DataFrame()
    if frame.empty:
        return
    truncated = len(frame) > limit
    frame = frame.head(limit).copy()
    names = {''.join(c for c in str(col).lower() if c.isalnum()): col for col in frame.columns}
    def find(*aliases):
        return next((names[a] for a in aliases if a in names), None)
    def numeric(col):
        return pd.to_numeric(frame[col], errors="coerce")
    def show(fig):
        fg = "#101827" if light_mode else "#E0F2FE"
        grid = "#DBEAFE" if light_mode else "#1B3959"
        fig.update_layout(template="plotly_white" if light_mode else "plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color=fg, margin=dict(l=20,r=20,t=55,b=30), height=350, colorway=["#008CFF", "#00BFE8", "#2859D9", "#78C8FF"])
        fig.update_xaxes(gridcolor=grid)
        fig.update_yaxes(gridcolor=grid)
        st.plotly_chart(fig, use_container_width=True, theme=None)
    st.subheader("Data Visualizations")
    st.caption(f"Charts use the selected output file ({len(frame):,} rows)." + (" Limited to the first 5,000 rows." if truncated else ""))
    month = find("yearmonth", "month")
    revenue = find("totalrevenue", "revenue", "totalsales")
    quantity = find("totalquantity", "netquantity", "quantity", "totalunits", "unitssold")
    product = find("description", "product", "productname", "stockcode")
    cluster = find("cluster", "prediction", "clusterid")
    actual = find("actual", "actualvalue", "label")
    predicted = find("predicted", "predictedvalue", "prediction")
    kind = PurePosixPath(output_key).parent.name.lower()
    if kind == "sales_prediction_metrics":
        metrics = [("Training Rows", "trainingrows"), ("Testing Rows", "testingrows"), ("RMSE", "rmse"), ("MAE", "mae"), ("R² Score", "r2")]
        for col, (label, alias) in zip(st.columns(5), metrics):
            field = find(alias)
            value = numeric(field).iloc[0] if field is not None else None
            formatted = "—" if pd.isna(value) else (f"{value:,.0f}" if alias.endswith("rows") else f"{value:.3f}")
            with col:
                st.markdown(f'<div class="metric-card"><div class="metric-label">{label}</div><div class="metric-value">{formatted}</div></div>', unsafe_allow_html=True)
        train, test = find("trainingrows"), find("testingrows")
        if train is not None and test is not None:
            split = pd.DataFrame({"Dataset": ["Training", "Testing"], "Rows": [numeric(train).iloc[0], numeric(test).iloc[0]]}).dropna()
            if not split.empty and (split["Rows"] >= 0).all() and split["Rows"].sum() > 0:
                show(px.pie(split, names="Dataset", values="Rows", hole=0.55, title="Training vs Testing Split", color_discrete_sequence=["#008CFF", "#00BFE8"]))
    elif kind == "sales_predictions" and find("actualquantity") is not None and find("predictedquantity") is not None:
        a, p = find("actualquantity"), find("predictedquantity")
        frame[a], frame[p] = numeric(a), numeric(p)
        chart = frame.dropna(subset=[a, p]).copy()
        if not chart.empty:
            hover = [c for c in [find("invoice"), find("stockcode"), find("price")] if c is not None]
            fig = px.scatter(chart, x=a, y=p, hover_data=hover, title="Actual vs Predicted Quantity", color_discrete_sequence=["#008CFF"])
            low, high = min(chart[a].min(), chart[p].min()), max(chart[a].max(), chart[p].max())
            if low == high:
                low, high = low - 1, high + 1
            fig.add_scatter(x=[low, high], y=[low, high], mode="lines", name="Perfect Prediction", line=dict(color="#94A3B8", dash="dash"))
            fig.update_xaxes(range=[low, high])
            fig.update_yaxes(range=[low, high], scaleanchor="x", scaleratio=1)
            show(fig)
            chart = chart.reset_index(drop=True)
            chart["Test Row"] = chart.index + 1
            show(px.line(chart, x="Test Row", y=[a, p], markers=True, title="Actual vs Predicted Comparison", labels={"value": "Quantity", "variable": "Series"}, color_discrete_sequence=["#008CFF", "#00BFE8"]))
        else:
            st.caption("No valid numeric predictions in this output partition.")
    elif kind == "preparation_audit":
        fields = [find("inputrows"), find("outputrows"), find("removedrows")]
        if any(field is None for field in fields):
            st.caption("Preparation audit columns are unavailable.")
            return
        values = [numeric(field).iloc[0] for field in fields]
        if any(pd.isna(value) or value < 0 for value in values):
            st.caption("Preparation audit contains invalid counts.")
            return
        before, after, removed = values
        rate = f"{removed / before:.1%}" if before else "—"
        metrics = [("Input Rows", f"{before:,.0f}"), ("Output Rows", f"{after:,.0f}"), ("Removed Rows", f"{removed:,.0f}"), ("Removal Rate", rate)]
        for col, (label, value) in zip(st.columns(4), metrics):
            with col:
                st.markdown(f'<div class="metric-card"><div class="metric-label">{label}</div><div class="metric-value">{value}</div></div>', unsafe_allow_html=True)
        if before > 0 and after + removed == before:
            retention = pd.DataFrame({"Status": ["Retained", "Removed"], "Rows": [after, removed]})
            fig = px.pie(retention, names="Status", values="Rows", hole=0.65, title="Data Retention", color="Status", color_discrete_map={"Retained": "#008CFF", "Removed": "#00BFE8"})
            fig.add_annotation(text=f"{after / before:.1%}<br>Retained", x=0.5, y=0.5, showarrow=False, font=dict(size=20))
            show(fig)
        chart = pd.DataFrame({"Metric": ["Input Rows", "Output Rows", "Removed Rows"], "Rows": values})
        show(px.bar(chart, x="Metric", y="Rows", text="Rows", title="Preparation Audit", color_discrete_sequence=["#008CFF"]))
    elif kind in ("cleaned_data", "data_without_missing", "data_without_duplicates"):
        st.caption("Prepared dataset preview. Select the preparation_audit output file to view removal statistics and charts.")
    elif kind in ("overview", "cleaning_audit", "missing_values"):
        values = frame.apply(pd.to_numeric, errors="coerce").iloc[0].dropna()
        if values.empty:
            st.caption("No numeric values in this output partition.")
        else:
            chart = values.rename_axis("Metric").reset_index(name="Value")
            show(px.bar(chart, x="Metric", y="Value", title=kind.replace("_", " ").title(), color_discrete_sequence=["#008CFF"]))
    elif kind == "numerical_summary" and "summary" in frame:
        for col in frame.columns:
            if col != "summary":
                chart = frame.loc[frame["summary"].isin(["min", "mean", "max"]), ["summary", col]].copy()
                chart[col] = pd.to_numeric(chart[col], errors="coerce")
                show(px.bar(chart, x="summary", y=col, title=f"{col} Statistics", color_discrete_sequence=["#008CFF"]))
    elif kind == "silhouette_scores" and find("k", "numclusters", "clusters") is not None and find("silhouettescore", "silhouette", "score") is not None:
        k, score = find("k", "numclusters", "clusters"), find("silhouettescore", "silhouette", "score")
        frame[score] = numeric(score)
        show(px.bar(frame, x=k, y=score, title="Silhouette Scores", color_discrete_sequence=["#008CFF"]))
    elif kind == "model_evaluation":
        st.caption("Model evaluation metrics are shown in the table because they may use different scales.")
    elif month is not None and revenue is not None:
        frame[revenue] = numeric(revenue)
        frame = frame.sort_values(month)
        show(px.bar(frame, x=month, y=revenue, title="Monthly Revenue", color_discrete_sequence=["#008CFF"]))
        show(px.line(frame, x=month, y=revenue, markers=True, title="Monthly Revenue Trend", color_discrete_sequence=["#008CFF"]))
        if quantity is not None:
            frame[quantity] = numeric(quantity)
            show(px.bar(frame, x=month, y=quantity, title="Monthly Quantity Sold", color_discrete_sequence=["#008CFF"]))
    elif product is not None and (revenue is not None or quantity is not None):
        metric = revenue if revenue is not None else quantity
        frame[metric] = numeric(metric)
        top = frame.dropna(subset=[metric]).nlargest(10, metric).sort_values(metric)
        show(px.bar(top, x=metric, y=product, orientation="h", title="Top Products", color_discrete_sequence=["#008CFF"]))
    elif actual is not None and predicted is not None and actual != predicted:
        frame[actual], frame[predicted] = numeric(actual), numeric(predicted)
        show(px.scatter(frame, x=actual, y=predicted, title="Actual vs Predicted", color_discrete_sequence=["#008CFF"]))
    elif cluster is not None:
        count_col = find("customercount")
        segment = find("customersegment") or cluster
        frame[segment] = frame[segment].astype(str)
        if count_col is not None:
            frame[count_col] = numeric(count_col)
            counts = frame.groupby(segment, as_index=False)[count_col].sum(min_count=1)
            show(px.bar(counts, x=segment, y=count_col, title="Cluster Distribution", color_discrete_sequence=["#008CFF"]))
        else:
            counts = frame[segment].value_counts().rename_axis("Cluster").reset_index(name="Customers")
            show(px.bar(counts, x="Cluster", y="Customers", title="Cluster Distribution", color_discrete_sequence=["#008CFF"]))
        frequency, monetary, recency = find("frequency"), find("monetary"), find("recency")
        if frequency is not None and monetary is not None:
            frame[frequency], frame[monetary] = numeric(frequency), numeric(monetary)
            show(px.scatter(frame, x=frequency, y=monetary, color=segment, hover_data=[recency] if recency else None, title="K-Means Customer Clusters", color_discrete_sequence=["#008CFF", "#00BFE8", "#2859D9", "#78C8FF"]))
    else:
        missing = find("missingcount", "missingvalues", "nullcount", "missing", "nulls")
        label = find("column", "columnname", "feature", "metric")
        if missing is not None and label is not None:
            frame[missing] = numeric(missing)
            show(px.bar(frame, x=label, y=missing, title="Missing Values by Column", color_discrete_sequence=["#008CFF"]))
        else:
            st.caption("No recognized chart schema for this output. The original table remains available.")


with st.sidebar:
    light_mode = st.toggle("Light mode", key="light_mode")
  

st.markdown("""
<style>
.stApp {background:#05070D;color:#FFFFFF;direction:ltr;}
[data-testid="stHeader"] {background:#05070D !important;border-bottom:1px solid #163B60;}
[data-testid="stDecoration"] {background:linear-gradient(90deg,#05070D,#008CFF,#00E5FF)!important;}
[data-testid="stSidebar"] {background:linear-gradient(180deg,#101827,#05070D);border-right:1px solid #163B60;}
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label,[data-testid="stSidebar"] h3 {color:#FFFFFF!important;text-shadow:0 0 8px #008cff55;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding:12px;border-radius:10px;transition:.25s;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover,[data-testid="stSidebar"] label:has(input:checked) {background:#10345A;box-shadow:0 0 12px #008cff44;}
[data-testid="stCaptionContainer"] p {color:#A5BBD5!important;}
.block-container {padding-top:3.8rem;}
.brand {font-size:30px;font-weight:800;color:#00D9FF;text-shadow:0 0 18px #008CFF;}
.brand-subtitle {font-size:11px;color:#7DD3FC;letter-spacing:3px;margin-bottom:25px;}
.hero {padding:35px;border-radius:20px;background:linear-gradient(120deg,#07152E,#103C9C,#0078BF);background-size:200% 200%;border:1px solid #168BFF;box-shadow:0 0 30px #008cff33;animation:flow 8s ease infinite;margin-bottom:24px;}
.hero h1 {color:white;font-size:36px;}
.hero p {color:#C4E5FF;}
.hero-label {color:#67E8F9;letter-spacing:3px;font-size:12px;}
.metric-card {background:linear-gradient(145deg,#101B2D,#080E19);border:1px solid #1B3959;border-radius:16px;padding:22px;min-height:110px;transition:.3s;}
.metric-card:hover {transform:translateY(-4px);border-color:#00BFFF;box-shadow:0 0 25px #00bfff44;}
.metric-label {color:#A5BBD5;font-size:14px;}
.metric-value {font-size:32px;font-weight:700;color:#00D9FF;text-shadow:0 0 12px #00d9ff55;}
.stButton > button {background:linear-gradient(90deg,#1459DF,#0099D9);color:white;border:1px solid #00BFFF;border-radius:10px;}
.stButton > button:hover {color:white;box-shadow:0 0 20px #00bfff66;}
.retail-table {overflow-x:auto;border:1px solid #1B3959;border-radius:10px;margin:12px 0;}
.retail-table table {width:100%;border-collapse:collapse;margin:0!important;}
.retail-table th {background:#10345A!important;color:#E0F2FE!important;text-align:left!important;padding:12px!important;}
.retail-table td {background:#080E19!important;color:#E0F2FE!important;padding:12px!important;border-color:#1B3959!important;}
@keyframes flow {0%,100% {background-position:0% 50%;}50% {background-position:100% 50%;}}
@media(prefers-reduced-motion:reduce){.hero{animation:none;}.metric-card{transition:none;}}

.stDownloadButton > button,.stDownloadButton > button:hover,.stDownloadButton > button:focus,.stDownloadButton > button:active {background:linear-gradient(90deg,#1459DF,#0099D9)!important;color:#FFFFFF!important;border:1px solid #00BFFF!important;border-radius:10px;}
.stDownloadButton > button p,.stDownloadButton > button span,.stDownloadButton > button svg {color:#FFFFFF!important;}
.stDownloadButton > button:hover {box-shadow:0 0 20px #00bfff66;}
</style>
""", unsafe_allow_html=True)


if light_mode:
    st.markdown("""
<style>
.stApp {background:#FFFFFF;color:#101827;}
[data-testid="stHeader"] {background:#FFFFFF!important;border-color:#BFDBFE;}
[data-testid="stHeader"] button {color:#101827!important;}
[data-testid="stSidebar"] {background:linear-gradient(180deg,#FFFFFF,#EFF6FF);border-color:#BFDBFE;}
.stApp h1,.stApp h2,.stApp h3,.stApp p,.stApp label,.stApp [data-testid="stMarkdownContainer"] {color:#101827!important;}
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label,[data-testid="stSidebar"] h3 {color:#101827!important;text-shadow:none;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover,[data-testid="stSidebar"] label:has(input:checked) {background:#DBEAFE;box-shadow:0 0 12px #008cff22;}
[data-testid="stCaptionContainer"] p {color:#475569!important;}
.brand {color:#0078DF;text-shadow:0 0 14px #00BFFF55;}
.brand-subtitle {color:#0369A1;}
.hero h1 {color:#FFFFFF!important;}
.hero p {color:#E0F2FE!important;}
.metric-card {background:linear-gradient(145deg,#FFFFFF,#EFF6FF);border-color:#BFDBFE;}
.metric-label {color:#334155;}
.metric-value {color:#0078DF;text-shadow:0 0 12px #00BFFF33;}
[data-testid="stFileUploaderDropzone"] {background:#EFF6FF;color:#101827;}
[data-testid="stFileUploaderDropzone"] small,[data-testid="stFileUploaderDropzone"] span {color:#334155!important;}
[data-testid="stFileUploaderDropzone"] button {background:#FFFFFF;color:#101827;border-color:#93C5FD;}
[data-testid="stAlert"] {background:#E0F2FE;color:#101827;}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:#BFDBFE;}
.stButton > button p {color:#FFFFFF!important;}
[data-testid="stSidebar"] button {color:#101827;}
[data-testid="stExpander"] summary,[data-testid="stExpander"] summary:hover,[data-testid="stExpander"] summary:focus {background:#EAF2FF!important;color:#101827!important;border-radius:8px;}
[data-testid="stExpander"] summary p,[data-testid="stExpander"] summary svg {color:#101827!important;}
[data-testid="stMetricValue"] {color:#101827!important;}
.retail-table {border-color:#BFDBFE;}
.retail-table th,.retail-table th:hover {background:#DBEAFE!important;color:#17365D!important;border-color:#BFDBFE!important;}
.retail-table td,.retail-table td:hover {background:#FFFFFF!important;color:#101827!important;border-color:#BFDBFE!important;}

.stDownloadButton > button,.stDownloadButton > button:hover,.stDownloadButton > button:focus,.stDownloadButton > button:active {background:linear-gradient(90deg,#1459DF,#0099D9)!important;color:#FFFFFF!important;border:1px solid #00BFFF!important;border-radius:10px;}
.stDownloadButton > button p,.stDownloadButton > button span,.stDownloadButton > button svg {color:#FFFFFF!important;}
.stDownloadButton > button:hover {box-shadow:0 0 20px #00bfff66;}
</style>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown('<div class="brand">RetailFlow</div><div class="brand-subtitle">ANALYTICS ENGINE</div>', unsafe_allow_html=True)
    st.caption("WORKSPACE")
    page = st.radio("Navigation", ["Overview", "New Analysis", "Job Monitoring", "Job History", "Results", "Downloads"], label_visibility="collapsed")
    st.divider()
    st.markdown("### ☁ AWS Cloud")
    st.caption("Apache Spark · EMR Serverless")
    connected, connection_error = cloud_status(owner)
    if connected:
        st.success("Cloud connection: Connected")
    else:
        st.warning("Cloud connection: Disconnected")
        with st.expander("Connection details"):
            st.text(connection_error)
    if st.button("Refresh connection"):
        cloud_status.clear()
        st.rerun()
    st.divider()
    st.caption("Developed by Wafaa & Natali")
    st.text(str(st.user.get("email", "Invited user")))
    if st.button("Sign out"):
        st.session_state.clear()
        st.logout()

st.caption("RETAILFLOW  /  " + page.upper())

if page == "Overview":
    st.title("Analytics Overview")
    st.markdown('<div class="hero"><div class="hero-label">CLOUD-POWERED RETAIL INTELLIGENCE</div><h1>Unlock the power of your data.</h1><p>Upload, analyze, monitor and explore retail data with Apache Spark.</p></div>', unsafe_allow_html=True)
    st.subheader("Dataset Overview")
    st.caption("Previous dataset analysis — reference values, not live results.")
    for col, (label, value) in zip(st.columns(4), [("Total Records", "1.06M"), ("Customers", "5,942"), ("Products", "5,305"), ("Countries", "43")]):
        with col:
            st.markdown(f'<div class="metric-card"><div class="metric-label">{label}</div><div class="metric-value">{value}</div></div>', unsafe_allow_html=True)
    st.subheader("Analysis Workflow")
    for col, title in zip(st.columns(3), ["01 · Upload & Configure", "02 · Submit & Monitor", "03 · View & Download"]):
        with col:
            with st.container(border=True):
                st.markdown(f"**{title}**")
    st.info("Open New Analysis from the sidebar to configure a job.")

elif page == "New Analysis":
    st.title("Create New Analysis")
    st.caption("Configure your cloud analytics job.")
    with st.container(border=True):
        st.subheader("01 — Upload Dataset")
        upload_key = f"dataset_{st.session_state.upload_version}"
        st.file_uploader("Choose a dataset (up to 150 MB)", type=["csv", "json", "parquet"], key=upload_key, on_change=save_dataset, args=(upload_key,))
        uploaded = st.session_state.saved_dataset
        preview, validation_error = validate_dataset(uploaded) if uploaded is not None else (None, None)
        dataset_valid = uploaded is not None and validation_error is None
        if uploaded is not None:
            if validation_error:
                st.error(validation_error)
                st.session_state.dataset_s3_uri = None
            else:
                st.success(f"Selected: {uploaded['name']} · {uploaded['size'] / 1024**2:.2f} MB")
            if st.session_state.dataset_s3_uri:
                st.success("Dataset uploaded to S3")
                st.code(st.session_state.dataset_s3_uri, language=None)
            elif st.button("Upload to AWS S3", disabled=not (connected and dataset_valid)):
                bar = st.progress(0, text="Connecting to S3...")

                def show_progress(percent):
                    label = "Finalizing upload..." if percent == 99 else f"Uploading to S3 · {percent}%"
                    bar.progress(percent, text=label)

                try:
                    st.session_state.dataset_s3_uri = upload_dataset(
                        owner, uploaded["name"], uploaded["data"], progress=show_progress)
                except Exception as exc:
                    st.session_state.dataset_s3_uri = None
                    bar.empty()
                    st.error(upload_error_message(exc))
                else:
                    st.rerun()
            elif dataset_valid:
                st.caption("File retained locally until uploaded to S3.")
            st.button("Remove selected dataset", on_click=clear_dataset)
        with st.expander("Dataset information & preview", expanded=True):
            a, b, c = st.columns(3)
            a.metric("File name", uploaded["name"] if uploaded else "—")
            b.metric("Format", uploaded["name"].rsplit(".", 1)[-1].upper() if uploaded else "—")
            c.metric("Size (MB)", f"{uploaded['size'] / 1024**2:.2f}" if uploaded else "—")
            if uploaded is not None:
                try:
                    if preview is None:
                        raise ValueError(validation_error or "Preview unavailable")
                    display_table([{"Column": str(column), "Data type": str(preview[column].dtype), "Sample value": str(preview[column].iloc[0]) if len(preview) else "—"} for column in preview.columns])
                    st.caption("Local preview — first 10 rows; not full dataset validation.")
                    display_table(preview)
                except Exception as exc:
                    st.warning(f"Preview unavailable: {exc}")
            else:
                display_table({"Column": [], "Data type": [], "Sample value": []})
    with st.container(border=True):
        st.subheader("02 — Select Operations")
        left, right = st.columns(2)
        with left:
            st.markdown("**Data Preparation**")
            prep = [name for name in ["Data Cleaning", "Dataset Summary"] if operation_checkbox(name)]
            st.caption("Cleaning options")
            cleaning = [name for name in ["Handle Missing Values", "Remove Duplicates"] if operation_checkbox(name)]
            prep += cleaning
        with right:
            st.markdown("**Analytics & Machine Learning**")
            analytics = [name for name in ["Top Products", "Monthly Sales", "K-Means Customer Segmentation", "Linear Regression"] if operation_checkbox(name)]
    with st.container(border=True):
        st.subheader("03 — Submit Analysis Job")
        st.caption("Processing engine: AWS EMR Serverless")
        st.write("Selected operations: " + (", ".join(prep + analytics) or "None"))
        task_map = {"Dataset Summary": "summary", "Top Products": "top_products", "Monthly Sales": "monthly_sales", "K-Means Customer Segmentation": "kmeans", "Linear Regression": "sales_prediction", "Data Cleaning": "data_cleaning", "Handle Missing Values": "handle_missing_values", "Remove Duplicates": "remove_duplicates"}
        unsupported = [name for name in prep + analytics if name not in task_map]
        tasks = [task_map[name] for name in prep + analytics if name in task_map]
        if unsupported:
            st.warning("Standalone operations not verified in the deployed driver: " + ", ".join(unsupported) + ". Deselect them before submission.")
        if validation_error:
            st.error("Submission blocked: " + validation_error)
        try:
            slots = remaining_jobs(owner)
            st.caption(f"Daily job allowance: {slots} of {DAILY_JOB_LIMIT} remaining. Resets at midnight UTC. Each selected operation uses one job.")
        except Exception:
            slots = 0
            st.warning("The daily quota could not be checked. Try again later.")
        if len(tasks) > slots:
            st.warning("Select no more operations than your remaining daily allowance.")
        if st.button("Submit Analysis Job", disabled=not (connected and dataset_valid and st.session_state.dataset_s3_uri and tasks and not unsupported and len(tasks) <= slots), type="primary"):
            fmt = uploaded["name"].rsplit(".", 1)[-1].lower()
            for task in tasks:
                token = uuid4().hex
                try:
                    with st.spinner(f"Submitting {task}..."):
                        job_id = submit_job(owner, st.session_state.dataset_s3_uri, task, fmt, token)
                    st.session_state["last_job_id"] = job_id
                    st.success(f"Submitted {task}: {job_id}")
                except Exception as exc:
                    st.error(f"Submission failed for {task}. Check your daily allowance and try again later.")
                    break
            st.caption("Open Job Monitoring to track execution.")

elif page in ["Job Monitoring", "Job History", "Results", "Downloads"]:
    st.title({"Job Monitoring": "Job Monitoring", "Job History": "Job History", "Results": "Analysis Results", "Downloads": "Download Outputs"}[page])
    st.caption("Live AWS EMR Serverless data")
    st.button("Refresh Status")
    try:
        jobs = list_jobs(owner)
        if page == "Job History":
            a, b, c = st.columns(3)
            a.metric("Total Jobs", len(jobs))
            b.metric("Completed", sum(j["state"] == "SUCCESS" for j in jobs))
            c.metric("Failed", sum(j["state"] == "FAILED" for j in jobs))
            status = st.selectbox("Filter by status", ["All"] + sorted({j["state"] for j in jobs}))
            display_table([{"Job ID": j["id"], "Name": j.get("name", ""), "Status": j["state"], "Created": str(j.get("createdAt", ""))} for j in jobs if status == "All" or j["state"] == status])
        else:
            eligible = jobs if page == "Job Monitoring" else [j for j in jobs if j["state"] == "SUCCESS"]
            if not eligible:
                st.info("No matching jobs available.")
            else:
                ids = [j["id"] for j in eligible]
                names = {j["id"]: j.get("name", j["id"]) for j in eligible}
                last = st.session_state.get("last_job_id")
                selected = st.selectbox("Select job", ids, index=ids.index(last) if last in ids else 0, format_func=lambda x: f"{names[x]} · {x}", key=f"select_{page}")
                job = job_details(owner, selected)
                if page == "Job Monitoring":
                    a, b, c = st.columns(3)
                    a.metric("Status", job["state"])
                    b.metric("Execution Duration", str(job.get("totalExecutionDurationSeconds", "—")) + " s")
                    c.metric("Job ID", selected)
                    st.write("Started:", str(job.get("startedAt", "—")))
                    st.write("Ended:", str(job.get("endedAt", "—")))
                    st.subheader("Execution Details & Errors")
                    st.write(job.get("stateDetails") or "No status details reported.")
                    st.json(job.get("jobDriver", {}))
                    st.caption("Full driver logs are available in AWS EMR Studio; this page shows job status details.")
                else:
                    files = output_files(owner, job)
                    if not files:
                        st.info("No readable output files found for this job.")
                    else:
                        display_table([{"File": f["Key"], "Bytes": f["Size"]} for f in files])
                        keys = [f["Key"] for f in files]
                        key = st.selectbox("Select output file", keys)
                        if page == "Results":
                            if st.button("Load preview"):
                                raw = read_output(owner, key)
                                ext = key.rsplit(".", 1)[-1].lower()
                                if ext in ("csv", "json", "parquet"):
                                    display_table(preview_dataset(raw, ext))
                                    st.caption("Preview of first 10 rows in selected output file.")
                                    try:
                                        display_visualizations(raw, ext, light_mode, key)
                                    except Exception as exc:
                                        st.warning(f"Visualization unavailable: {exc}")
                                else:
                                    st.text(raw[:10000].decode("utf-8", errors="replace"))
                        else:
                            if st.button("Prepare selected output"):
                                st.download_button("Download Selected Output", read_output(owner, key), file_name=PurePosixPath(key).name)
                            if st.button("Prepare all outputs"):
                                if sum(f["Size"] for f in files) > 100 * 1024**2:
                                    st.warning("Combined outputs exceed 100 MB; download individual files of up to 100 MB instead.")
                                else:
                                    archive = io.BytesIO()
                                    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                                        for k in keys:
                                            z.writestr(k, read_output(owner, k))
                                    st.download_button("Download All Outputs", archive.getvalue(), file_name="outputs.zip")
    except Exception as exc:
        st.error("The request could not be completed. Please try again later.")
