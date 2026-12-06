# Sands Point Hotel AI Management Intelligence Platform

A local Windows application for interactive hotel reporting, workbook exploration, and natural-language questions.

## Start the app

Install Python 3.11 or later if needed. In File Explorer, open the project folder, type **powershell** into the address bar, and press Enter. Run these commands one at a time. If the existing **.venv** folder works, start with the second command.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\Activate.ps1
streamlit run app.py --server.address=127.0.0.1
```

If Python 3.11 is unavailable, use **py -m venv .venv** with your installed Python. If PowerShell blocks activation, run **.\.venv\Scripts\python.exe -m streamlit run app.py --server.address=127.0.0.1**. Open http://127.0.0.1:8501. Press **Ctrl+C** in PowerShell to stop the server.

## Add the real Excel workbooks

The project uses these workbooks from **data/raw**:

- **Daily_Sales_Report_2026-09-01.xlsx**
- **Room_Revenue_2026-09-01.xlsx**
- **Occupancy_Statistics_Report_2026-09-01.xlsx**

If they are missing, copy the files from Downloads into **data\raw** or run the following commands from the project folder.

```powershell
New-Item -ItemType Directory -Path '.\data\raw' -Force
Copy-Item -LiteralPath '..\Daily_Sales_Report_2026-09-01.xlsx','..\Room_Revenue_2026-09-01.xlsx','..\Occupancy_Statistics_Report_2026-09-01.xlsx' -Destination '.\data\raw'
```

Drop later exports into **data/raw** and click **Refresh report folder**. The app scans the folder on every Streamlit run and verifies file type by worksheet columns. Keep a **YYYY-MM-DD** date in each filename or label the date **Business Date** or **Report Date** before the worksheet headers within the first 20 rows. Explicit workbook dates take precedence over the filename. Stay dates and file modification dates do not determine the business date.

You can also save a new version through **Report Explorer → Add workbooks**. It stores unchanged bytes under **data/raw/versions/**. Analytics uses one usable workbook per report type and business date. Managed uploads take precedence over loose files, and the most recently modified file wins within each group. Identical file copies are excluded. If identical bytes are assigned conflicting filename dates, the copies require review before being included. Older versions, undated workbooks, and their status remain in the Explorer and Data Quality Center.

## Enable Ollama (optional)

The Python assistant works without a model. To enable local Ollama interpretation and explanation ordering, install or start Ollama for Windows, then use **ollama list** to see the local model names. If none are installed, use **ollama pull MODEL_NAME**, replacing **MODEL_NAME** with the name of a local model you choose from the [Ollama library](https://ollama.com/library).

In the project folder, copy the example settings and open the new file in VS Code:

```powershell
Copy-Item -LiteralPath '.env.example' -Destination '.env'
```

Enter the exact local model name after **OLLAMA_MODEL=**. If it is blank, the app selects the first available local model in alphabetical order. Leave **OLLAMA_URL** at **http://127.0.0.1:11434** unless Ollama uses another loopback port. Set **OLLAMA_TIMEOUT_SECONDS** between 1 and 60 seconds. Restart Streamlit after editing .env.

The app checks local availability with **/api/tags** and calls **/api/chat** for structured intent selection and ordering verified sentences. Python validates the result against a fixed set of report operations and calculates every figure. Query prompts include the question and this operation list. Explanation prompts contain the verified aggregate statements, while reservation tables and raw worksheet records stay in the Python UI. Model outages or invalid responses fall back to Python. [Ollama model listing](https://docs.ollama.com/api/tags) · [Ollama chat API](https://docs.ollama.com/api/chat)

## Use the application

- **Dashboard** shows Plotly charts and validated metrics. Use the sidebar date range to filter. POS sales sum the reconciled daily **Shift Total** figures within the selected range. Room revenue and occupancy headline figures show the latest workbook of their respective types within that range. Historical points retain each workbook's date.
- **AI Management Assistant** answers questions about POS sales, room amounts, reservation rankings and statuses, occupancy statuses, business-date summaries, and data quality. Ask a follow-up such as “What about September 1, 2026?” to reuse the previous query type. Enter an exact date when referencing a specific day. Results show the source workbook and can be exported as CSV.
- **Report Explorer** browses workbooks and their worksheets. Search all fields, apply a column text filter, choose a sort order, and download the resulting rows as Excel.
- **Data Quality Center** shows workbook and schema issues, missing report types on observed business dates, and Excel-row findings for missing values, duplicate records, date and number errors, and conflicts.
- **Management Insights** shows leading categories and room types and review items. The daily change rule flags verified changes of 20% or more between consecutive calendar dates when the prior value is positive.
- **Reports and Exports** lets you select a PDF or plain-text executive briefing and specific dashboard charts. Charts open together in an interactive HTML file. Selecting multiple file types bundles them in one ZIP.

### Metric definitions

- **POS Shift Total** = **Amount − Discount Total + Tax Total** on each line. Exports with blank required financial fields, repeated identifiers, or reconciliation errors are held out of total calculations.
- **Reported Room Amount** sums the **Amount** column by workbook. The export leaves its currency and accounting basis unspecified. Room amounts and POS sales remain separate. Reservations count distinct **Res** IDs within the report.
- **Rooms Marked In House** counts distinct **Room#** values explicitly marked **In House**. An occupancy percentage requires a confirmed inventory. The occupancy status chart counts report records after removing exact duplicates.
- Formula fields are read from saved Excel results. Recalculate and save future exports in Excel if formula cells appear blank. The occupancy export's **S.O.B** header maps to **S.O.B.** in analytics.

This is a local application. Keep workbook files and downloaded guest information private. Git ignores the source workbooks and .env. **Cashier Report** remains reserved for a future schema.


## Host a private copy on Streamlit Community Cloud

Deploy the GitHub repository from branch **main** with **streamlit_app.py** as the main file and Python **3.11**. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/), connect your GitHub account, and authorize access to the private repository. After deployment, confirm **Only specific people can view this app** under **Settings → Sharing**. [Deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

The application repository contains code and tests. Shared hotel workbooks belong in the separate private **sandspointhotelpy-hue/sands-point-hotel-reports** repository. Add dated Excel reports at its root on **main**. The cloud app includes a **Refresh private reports** button. The local Windows app can use local Ollama.

### Connect the private report repository

1. Create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new) under **sandspointhotelpy-hue**. Choose **Only select repositories**, select **sands-point-hotel-reports**, and set **Repository permissions → Contents** to **Read-only**.
2. In Streamlit **App settings → Secrets**, add this TOML and save. Use your token and a unique, randomly generated access code of at least 16 characters.

```toml
SANDS_POINT_REPORT_TOKEN = "your-fine-grained-token"
SANDS_POINT_ACCESS_CODE = "your-long-random-hotel-access-code"
```

3. Open the app and enter the hotel access code. The shared workbooks load automatically for each authorized viewer. To add future reports, commit them to the private report repository. The local Windows app also accepts workbook uploads in Report Explorer.

Enter the token in Streamlit Secrets. The app receives a read-only credential for the separate repository. Keep **Settings → Sharing → Only specific people can view this app** for use with hotel reports. [Streamlit Secrets guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## Project layout and checks

- **app.py** starts the Streamlit app and refreshes workbook discovery.
- **backend/data/** discovers, loads, and validates workbooks.
- **backend/analytics/** calculates metrics, routes queries, and builds Plotly figures.
- **backend/agents/** coordinates the management assistant.
- **backend/llm/** connects to local Ollama.
- **backend/exports/** generates Excel, CSV, PDF, and text files.
- **pages/** contains the six Streamlit pages.

Run the test suite in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
