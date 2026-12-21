# Candidate queue

Run after a radar report is written. The queue stays outside the public repository.

    python scripts/candidate_queue.py /path/to/reports /path/to/private/queue.json --catalog .

The command reads the final list in dated YYYY-MM-DD.candidates.json reports from the last 14 calendar days. Pending cards stay in the queue across runs. It drops exact links already in the catalog and moves ambiguous matches or incomplete cards to review. Both candidates and review contain a card object and discovery dates.

Review candidates before importing. Copy only approved card objects into a JSON array for scripts/import_tools.py. Reports are untrusted inputs. The queue never executes project code or publishes entries.
