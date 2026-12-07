# Thesis Radar

Have a thesis idea but aren't sure where to start? Thesis Radar helps Metropolia students find related theses and turn a broad topic into a question they can try out.

- **Find examples.** Type a topic like `embedded` or `LoRaWAN` to see related Metropolia theses and open their original Theseus pages.
- **See what others already tried.** Gemini compares your idea with the available abstracts and shows which papers its suggestions are based on.
- **Find a next step.** For example, an existing thesis might explain how to update firmware while a device is running. Your follow-up could be to build a prototype and measure how much extra memory the update needs. That's a concrete idea to discuss with your supervisor.

## Try it

1. Enter a topic and click **Compare theses**.
2. If an abstract is missing, open the Theseus link and paste the abstract into the field under that paper.
3. Click **Analyze with supplied abstracts** to see how your idea overlaps with the papers and what you could explore next.

## Run locally

You'll need Python 3.10+ and an internet connection. Set a Gemini API key to use the AI features. You can search for theses without one.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$key = Read-Host "Gemini API Key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $key).Password
.\.venv\Scripts\python.exe -m flask --app radar_ready run
```

Open [localhost:5000](http://127.0.0.1:5000/).

## Screenshots

**1. Find related theses**

![Search results for embedded systems theses](screenshots/search-results.png)

**2. Add an abstract if needed**

![An abstract pasted into its matching Theseus result](screenshots/abstract-input.png)

**3. Get ideas for what to test next**

![Gemini suggestions for an embedded firmware thesis](screenshots/ai-analysis.png)
