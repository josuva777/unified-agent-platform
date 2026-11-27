"""Everyday Software Suites: Strict Grounding Mode, SM-2 Anki Flashcards, Reverse-API Harvester & Local CSV Analytics."""

from __future__ import annotations

import csv
import io
import re
import shlex
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from uap.core.storage import LocalDatabase, utc_now_iso


TRACKING_HEADERS = {"cookie", "user-agent", "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform", "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "x-fb-lsd", "x-client-data"}


class EverydaySuites:
    """Zero-bloat local everyday software capabilities built directly into the platform."""

    def __init__(self, db: LocalDatabase) -> None:
        self.db = db

    def strict_grounded_query(self, question: str, limit: int = 5) -> Dict[str, Any]:
        """
        NotebookLM-Style Strict Grounding Mode:
        Searches only indexed local/mounted vault docs and returns exact [file:line] citations.
        Refuses to fabricate an answer when zero grounded matches exist.
        """
        terms = [t for t in re.findall(r"[a-zA-Z0-9_]{3,}", question.lower())]
        docs = self.db.query_all(
            "SELECT doc_id, rel_path, content FROM memory_docs WHERE superseded_by IS NULL"
        )
        citations: List[Dict[str, Any]] = []
        for doc in docs:
            for lineno, line in enumerate(doc["content"].splitlines(), start=1):
                low = line.lower()
                hits = sum(1 for t in terms if t in low)
                if hits > 0:
                    citations.append(
                        {
                            "score": hits,
                            "citation": f"[{doc['rel_path']}:{lineno}]",
                            "rel_path": doc["rel_path"],
                            "line": lineno,
                            "excerpt": line.strip()[:220],
                        }
                    )
        citations.sort(key=lambda c: c["score"], reverse=True)
        top = citations[:limit]
        if not top:
            return {
                "grounded": False,
                "answer": "No grounded evidence found in your local vault or mounted folders. Refusing to hallucinate.",
                "citations": [],
            }
        answer_lines = [f"{c['excerpt']} {c['citation']}" for c in top]
        return {
            "grounded": True,
            "answer": "\n".join(answer_lines),
            "citations": top,
        }

    def create_flashcard(self, front: str, back: str, deck: str = "default", source_ref: str = "") -> Dict[str, Any]:
        fid = f"fc_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO flashcards (id, deck, front, back, source_ref, interval_days, ease_factor, repetitions, next_review_at, created_at)
            VALUES (?, ?, ?, ?, ?, 1, 2.5, 0, ?, ?)
            """,
            (fid, deck.strip() or "default", front.strip(), back.strip(), source_ref.strip(), now, now),
        )
        return self.db.query_one("SELECT * FROM flashcards WHERE id = ?", (fid,))  # type: ignore[return-value]

    def list_flashcards(self, deck: str | None = None) -> List[Dict[str, Any]]:
        if deck:
            return self.db.query_all("SELECT * FROM flashcards WHERE deck = ? ORDER BY next_review_at ASC", (deck,))
        return self.db.query_all("SELECT * FROM flashcards ORDER BY next_review_at ASC")

    def review_flashcard_sm2(self, card_id: str, quality: int) -> Dict[str, Any]:
        """Real SM-2 Spaced Repetition scheduling (quality 0..5)."""
        card = self.db.query_one("SELECT * FROM flashcards WHERE id = ?", (card_id,))
        if not card:
            raise KeyError(f"Flashcard '{card_id}' not found")
        q = max(0, min(5, int(quality)))
        reps = int(card["repetitions"])
        interval = int(card["interval_days"])
        ef = float(card["ease_factor"])

        if q < 3:
            reps = 0
            interval = 1
        else:
            if reps == 0:
                interval = 1
            elif reps == 1:
                interval = 6
            else:
                interval = max(1, round(interval * ef))
            reps += 1

        ef = max(1.3, round(ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 2))
        next_due = (datetime.now(timezone.utc) + timedelta(days=interval)).isoformat()
        self.db.execute(
            """
            UPDATE flashcards
            SET interval_days = ?, ease_factor = ?, repetitions = ?, next_review_at = ?
            WHERE id = ?
            """,
            (interval, ef, reps, next_due, card_id),
        )
        return self.db.query_one("SELECT * FROM flashcards WHERE id = ?", (card_id,))  # type: ignore[return-value]

    def harvest_curl_to_api_tool(self, curl_command: str) -> Dict[str, Any]:
        """
        Reverse-API Network Harvester:
        Parses a browser-captured cURL command, strips tracking/fingerprint headers,
        redacts bearer/auth secrets into env vars, and outputs a clean reusable Python httpx snippet.
        """
        tokens = shlex.split(curl_command.replace("\\\n", " "))
        method = "GET"
        url = ""
        headers: Dict[str, str] = {}
        data_body = None
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in {"-X", "--request"} and i + 1 < len(tokens):
                method = tokens[i + 1].upper()
                i += 2
            elif tok in {"-H", "--header"} and i + 1 < len(tokens):
                raw_h = tokens[i + 1]
                if ":" in raw_h:
                    k, v = raw_h.split(":", 1)
                    k_clean = k.strip()
                    if k_clean.lower() not in TRACKING_HEADERS:
                        if k_clean.lower() == "authorization":
                            headers[k_clean] = "Bearer ${API_TOKEN}"
                        else:
                            headers[k_clean] = v.strip()
                i += 2
            elif tok in {"-d", "--data", "--data-raw", "--data-binary"} and i + 1 < len(tokens):
                data_body = tokens[i + 1]
                if method == "GET":
                    method = "POST"
                i += 2
            elif tok.startswith(("http://", "https://")):
                url = tok
                i += 1
            else:
                i += 1

        if not url:
            raise ValueError("No HTTP/HTTPS URL found in cURL command.")

        code = (
            "import os, httpx\n\n"
            f"url = {url!r}\n"
            f"headers = {headers!r}\n"
            "if 'Authorization' in headers:\n"
            "    headers['Authorization'] = f\"Bearer {os.environ.get('API_TOKEN', '')}\"\n"
            f"resp = httpx.request({method!r}, url, headers=headers, content={data_body!r})\n"
            "resp.raise_for_status()\n"
            "print(resp.text)\n"
        )
        return {
            "method": method,
            "url": url,
            "clean_headers": headers,
            "has_body": data_body is not None,
            "generated_python": code,
        }

    def analyze_csv_local(self, csv_text: str) -> Dict[str, Any]:
        """Local CSV Swiss-Army Knife: instant schema, null counts, and numeric min/max/mean at $0.00 tokens."""
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        rows = list(reader)
        cols = reader.fieldnames or []
        summary: Dict[str, Any] = {}
        for col in cols:
            vals = [r.get(col, "") for r in rows]
            non_empty = [v for v in vals if v is not None and str(v).strip() != ""]
            nums: List[float] = []
            for v in non_empty:
                try:
                    nums.append(float(str(v).replace(",", "")))
                except ValueError:
                    pass
            col_info: Dict[str, Any] = {
                "non_empty": len(non_empty),
                "nulls": len(vals) - len(non_empty),
                "unique": len(set(non_empty)),
            }
            if nums and len(nums) == len(non_empty):
                col_info["type"] = "numeric"
                col_info["min"] = min(nums)
                col_info["max"] = max(nums)
                col_info["mean"] = round(sum(nums) / len(nums), 4)
            else:
                col_info["type"] = "text"
            summary[col] = col_info
        return {"row_count": len(rows), "columns": cols, "summary": summary, "tokens_used": 0}
