# Thesis Radar

A small Flask app for Metropolia students who want to check how a potential thesis topic overlaps with earlier work and find a more specific research question.

The app searches Metropolia's Theseus collection through Finna and links to the original records. Gemini embeddings rank candidate papers. When abstracts are available, Gemini compares them with the student's idea and proposes follow-up questions with numbered references to the displayed papers.

## Run locally (Windows PowerShell)

Requires Python 3.10+ and internet access.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$key = Read-Host "Gemini API Key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $key).Password
.\.venv\Scripts\python.exe -m flask --app radar_ready run
```

Open [localhost:5000](http://127.0.0.1:5000/). You can leave the key unset to use Finna search by relevance.

## Try it

1. Enter a topic such as **nursing** or **LoRaWAN** and select **Compare theses**.
2. Open a thesis title to see its Theseus record. If the app could not retrieve an abstract, open the paste field under that result and paste its public abstract.
3. Select **Analyze with supplied abstracts**. Match the numbered references in the analysis to the displayed records.

The analysis uses abstracts available for the current search. It is an exploratory comparison of research topics. Confirm proposed research gaps against the full papers and wider literature.

## Screenshots

### Search results

![Thesis Radar showing embedded systems thesis search results](screenshots/search-results.png)

### Add a source abstract

![Pasting the original Theseus abstract into the matching record](screenshots/abstract-input.png)

### Example Gemini analysis

![Gemini analysis and proposed follow-ups for an embedded firmware thesis](screenshots/ai-analysis.png)
