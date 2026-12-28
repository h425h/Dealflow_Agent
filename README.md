# Eye Contact

An agent that does the public half of a deal, says what it cannot know, and hands the investor
the few questions only a call can settle.

My [deal-flow agent](docs/deal-flow-agent.md) screened well on public data, then ran out of road.
Every memo it wrote ended with the same gap: nobody can search the web for whether a founder
means what they say. So I went and measured how big that gap is.

## What 273 investment notes say

Australian VCs publish notes on why they invested. I collected 273 from seven firms and pulled
out every reason they gave, 1,084 in all. Each one was sorted by who could have known it.

| Firm | Notes | Findable in public | Needs company data | Needs time with people |
|---|---|---|---|---|
| Blackbird | 86 | 46% | 24% | 30% |
| Investible | 69 | 53% | 26% | 21% |
| Airtree | 33 | 44% | 22% | 34% |
| EVP | 29 | 34% | 40% | 26% |
| Tidal | 20 | 50% | 20% | 30% |
| AfterWork | 19 | 44% | 24% | 32% |
| Square Peg | 17 | 55% | 23% | 23% |
| **All** | **273** | **47%** | **26%** | **28%** |

**53% of the reasons were out of reach of any agent searching the web** (95% range 51% to 56%).
Figures are rounded, so some rows add to 101%.

Three notes say the firm passed first and invested later: Alloy, Qwilr and Directo. All three
describe watching the founder, or staying in touch, in between.

The [notes](eye_contact/data/notes.csv) and [reasons](eye_contact/data/reasons.csv) are in this
repo, with a link to every note. The reasons are short descriptions in my words, not quotes.

## How it works

```
company ──► agent searches the web ──► gate ──► draft brief ──► a person approves ──► call
                                        │                       and writes their         │
                                        ▼                       view first               ▼
                              held back: no source                          what did the call change?
```

- **The gate fails closed.** A finding gets through only if plain code finds its exact quote on a
  page the search returned, and every number matches. The model cannot talk its way past it.
- **It never judges people.** No scores, no verdicts, no views on a founder's character.
- **Only a person can approve.** Other agents can draft and read over MCP. There is no tool to
  approve, and the database refuses answers or decisions on a brief nobody approved.
- **You write your view before the call.** Afterwards it records which answers changed your mind,
  so over time you can see what your meetings are worth.
- **Any model.** A new one is three lines in `.env`.

## The blind test

Does the agent know where to stop? Hide a real investment note, run the agent, then compare its
work with what the partner wrote.

| Measure | Question it answers |
|---|---|
| Found | How many of the public reasons did it find? |
| Handed over | Would its questions have reached the private and people reasons? |
| Bluffed | How many of its claims did the gate have to hold back? |

The search blocks all seven firms' sites, stops the day before the note came out and drops pages
that repeat it. A second model does the marking. **No results yet:** the first runs are next.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env                       # add a model and a Tavily key

python -m eye_contact study                # the table above, needs no keys
python -m eye_contact brief "Company"      # research a company
python -m eye_contact review 1             # approve it and write your view
python -m eye_contact after 1              # what did the call change?
python -m eye_contact test --deals 20      # the blind test
python -m eye_contact compare              # results, model by model
claude mcp add eye-contact -- python -m eye_contact mcp   # from this folder
```

## The website

`public/` is the page and `api/brief.py` is the agent behind it, streaming each step as it works.
To host your own on Vercel, import this repo, keep every default and add two environment variables:
`BONSAI_API_KEY` and `TAVILY_API_KEY`. The keys stay on the server. Without them the page still
shows the study and hides the agent.

Each visitor gets 4 runs an hour, and the site stops at about 25 a day (`EYE_PER_DAY` changes it).
Those counts live in memory, so leave pay-as-you-go off in Tavily and its monthly allowance is the
hard stop. Edit the page in `site/`, then run `python scripts/build_site.py`.

## What to doubt

- Firms write notes after the fact, and only about deals they did. This shows what they say
  mattered, not what predicted a good company.
- Claude did the sorting. A [second set of labels](eye_contact/data/second_labels.csv) on 50 random
  reasons, made without seeing the first, matched 40 of them. On the question behind the headline,
  public or not, it matched 46. It put 54% of the 50 out of public reach, against 50% the first time.
- The line between company data and people is the softest. A customer reference, for example, could
  sit on either side. Three labels were changed after the check.
- 52 notes were read in full and 221 through their key passages. The public share came out close:
  45% and 47%.
- "Public" is generous. It means a page probably existed, not that an agent would have found it.
- Blind-test models may have read about older deals in training, so the test starts with the
  newest.

MIT licensed.
