"""Claude writes a two-sentence explanation for each flag from the flag's own numbers. If a sentence carries
a number the flag does not, the explanation is rejected and the flag keeps its template headline."""

from __future__ import annotations

import json

import anthropic

from checks import NUM, _num, _traced
from pmw.agent import MODEL, PRICE_IN, PRICE_OUT
from pmw.opportunities import all_flags
from pmw.paths import REPORTS
from pmw.semantic import connect

PROMPT = """Write two short sentences for a hospital finance analyst about this flag, using only these numbers.
Sentence one: what the data shows. Sentence two: the question the {team} should answer before acting
(for example {example}). Plain words, no
jargon, no numbers that are not below. At most 45 words in all. Do not mention the gap per 1,000 services (the page shows it
with its caveat); never call any number here a dollar total.
Flag: {headline}
Numbers: {numbers}"""

ASK = {
    "payer": {"team": "contracting team", "example": "whether a carve-out or a different fee schedule explains it"},
    "productivity": {"team": "physician enterprise", "example": "part-time clinical effort, teaching or research time, or work billed mostly to other payers"},
    "cross": {"team": "contracting team", "example": "whether a carve-out, a bundled rate, or a different fee schedule explains it"},
}


def main() -> None:
    client = anthropic.Anthropic()
    flags, cost = all_flags(connect()), 0.0
    for f in flags:
        msg = client.messages.create(model=MODEL, max_tokens=2000, output_config={"effort": "low"},
                                     messages=[{"role": "user", "content": PROMPT.format(headline=f["headline"], numbers=json.dumps(f["numbers"]), **ASK[f["workspace"]])}])
        cost += msg.usage.input_tokens * PRICE_IN + msg.usage.output_tokens * PRICE_OUT
        text = next((b.text for b in msg.content if b.type == "text"), "").strip()
        pool = [_num(m) for m in NUM.findall(f["headline"] + " " + json.dumps(f["numbers"]))]
        pool = [p for p in pool if p is not None]
        untraced = [m for m in NUM.findall(text) if _num(m) is not None and
                    not _traced(_num(m), pool, len(m.split(".")[1]) if "." in m else 0)]
        f["explanation"] = None if untraced else text
        f["explanation_rejected"] = untraced or None
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "flags.json").write_text(json.dumps({"flags": flags, "cost_usd": round(cost, 4)}, indent=2, default=str))
    print(f"{len(flags)} flags, {sum(f['explanation'] is not None for f in flags)} explained, ${cost:.3f}")


if __name__ == "__main__":
    main()
