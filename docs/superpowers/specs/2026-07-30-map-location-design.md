# Map Location Decision Desk — Design

**Status:** Approved for planning

## Objective

Add a Desktop workspace that helps a human compare candidate retail locations
before committing to a lease. The workspace must use map evidence, transparent
calculations, and AI explanation to surface advantages, drawbacks, investment
pressure, and the next observations a person needs to verify onsite.

It is a decision-support tool. It does not promise sales, invent actual footfall,
or give financial advice.

## Product outcome

For a selected business profile and one or more candidate addresses, a user can:

1. Collect fresh location evidence from the configured map provider.
2. Compare candidates on demand, accessibility, competition, operating cost,
   location fit, and resilience.
3. Review exactly which observed or manually entered inputs produced a score.
4. Read an AI narrative that cites those inputs, states uncertainty, and lists
   onsite checks before making a commitment.

## First-release scope

### Inputs

The assessment form collects the following values. A missing input remains
explicitly missing; the UI never silently fills it with demonstration data.

| Group | Required in first release | Optional in first release |
| --- | --- | --- |
| Business profile | industry template, store format, target customer, planned trading hours | expected customer unit price, delivery share |
| Candidate | address, city, candidate name | unit area, frontage/visibility notes, parking/temporary-stop notes |
| Capital plan | monthly rent, deposit/prepaid-rent months, fit-out cost, equipment cost, opening marketing, working-capital months | transfer fee, licence and service fees, inventory |
| Operating model | target gross margin, monthly staff cost, other monthly fixed costs | target conversion rate, target daily orders |

The first templates are food and beverage, community retail, and office-service
retail. They alter score weights and questions but do not change the common data
model.

### Map evidence

The Baidu Maps MCP adapter is the first provider. It must retrieve, timestamp,
and store an evidence record for each successful request:

| Evidence | First source | Output use |
| --- | --- | --- |
| Candidate coordinates | `map_geocode` | map pin and radius centre |
| Nearby places | `map_search_places` / place details | competitors, complementary businesses, anchors and land-use proxy |
| Travel reachability | directions and directions matrix | walking, public transport and driving time to transport nodes and anchors |
| Road conditions | road traffic tool when available | congestion risk, not a pedestrian count |
| Weather | weather tool | present weather alert and operating-resilience note |

The provider protocol remains provider-neutral so an AMap adapter can be added
without rewriting the score model or UI.

### Evidence classifications

Every displayed value uses one of these labels:

- **Observed:** returned directly by a provider, with query time and scope.
- **Calculated:** computed from observed values and visible formula inputs.
- **Manual:** supplied by the user and awaiting onsite or lease-document proof.
- **Proxy:** a directional signal, not a measured fact.
- **Missing:** needed for a dependable conclusion but not available.

Footfall is a proxy in the first release. Nearby transit, office, residential,
school, commercial and anchor POIs can support a *footfall potential* signal;
they must never be shown as actual person counts. Actual historical footfall
requires a licensed mobility/footfall provider or an approved manual count.

### Scoring model

The score is a weighted index from 0 to 100 plus a separate confidence from 0
to 100. It is not a sales forecast.

Default weights for food and beverage are:

| Dimension | Weight | Example inputs |
| --- | ---: | --- |
| Demand and customer fit | 25% | residential, offices, schools, anchors, operating-hours fit |
| Capital and cash health | 25% | total opening capital, monthly burn, break-even, cash buffer |
| Accessibility | 15% | travel time, transit, congestion, manual visibility/parking checks |
| Competition headroom | 15% | direct competitor count, distance, substitutes and complementary POIs |
| Location and format fit | 10% | commercial/residential/office mix and store-format match |
| Operating resilience | 10% | weather exposure, customer concentration and manual risk checks |

Each dimension shows its weight, raw inputs, sub-score, data condition, and an
explanation. Industry templates may change weights, but every change remains
visible and user-adjustable.

Confidence is based on evidence freshness, coverage, source quality, and
whether critical manual inputs were supplied. A high score with low confidence
cannot produce a strong recommendation.

### Capital and investment analysis

The tool computes, from user-provided assumptions:

```text
opening capital = deposit + prepaid rent + transfer fee + fit-out + equipment
                + licences and fees + inventory + opening marketing
                + working capital

monthly fixed cost = rent + staff + utilities/management + other fixed costs

monthly break-even revenue = monthly fixed cost / target gross-margin rate
daily break-even revenue = monthly break-even revenue / operating days
```

When a target unit price and conversion assumptions are supplied, the report can
also show the target daily orders needed to break even. It labels this as a
scenario calculation, not a prediction.

The product shows two separate percentage outputs:

1. **Candidate investment priority:** normalized allocation across the selected
   candidates, only when each candidate has adequate confidence.
2. **Capital composition:** each opening-capital component as a share of total
   opening capital, with an explicit working-capital buffer.

It must not state an expected ROI or recommend a monetary investment amount
without user-supplied operating assumptions.

### AI report contract

The AI receives a structured assessment payload, not raw unbounded map results.
Its output has five fixed sections:

1. Recommendation: recommend, proceed with conditions, or deprioritize.
2. Advantages: evidence-backed positives.
3. Risks and counter-evidence: factors that weaken the recommendation.
4. Capital pressure: scenario outputs and which assumptions drive them.
5. Onsite verification: short checklist ordered by decision impact.

Each claim must cite one or more evidence identifiers or explicitly be marked
as a hypothesis. The generated report must state the score confidence and the
most material missing information. The model cannot convert proxy footfall into
an absolute count.

## Experience

The workspace uses a three-stage flow:

1. **Create assessment:** select industry template, enter business assumptions,
   and add one to five candidate addresses.
2. **Compare candidates:** map pins plus a sortable table of score, confidence,
   capital pressure, competition, reachability, area composition and blockers.
3. **Review one location:** evidence ledger, score breakdown, cost scenario,
   AI report and onsite checklist.

The existing `/map-location` route becomes this workspace. It must begin in an
empty, clearly guided state instead of showing fictional candidate results.

## Architecture

The feature stays outside Hermes' core model-tool surface.

```text
Desktop workspace
  -> typed map-location client
  -> map-location service/plugin boundary
  -> configured map MCP provider
  -> normalized evidence + deterministic scoring
  -> optional AI report prompt using the structured assessment payload
```

Shared TypeScript types define request, evidence, score, confidence and report
shapes. Provider code owns request mapping and response normalization. The
scoring module is pure and testable. The desktop UI only reads typed assessment
data and initiates explicit user actions; it never receives a map API key.

The service returns partial results when a provider can answer only part of a
request. It carries per-query errors forward to the UI rather than replacing
them with mock data.

## Error handling and safety

- No configured provider: show setup guidance and do not enable analysis.
- Provider request failure: retain inputs, show the failed evidence row and
  allow retry.
- Partial provider results: calculate only supported dimensions and lower
  confidence.
- Missing business assumptions: calculate no capital-health score and state
  the missing field.
- API keys remain server-side in Hermes configuration; never serialize them to
  Desktop state, logs, or repository files.
- The report always carries a decision-support disclaimer and date/time of map
  evidence.

## Validation

1. Provider contract tests normalize Baidu geocode, POI, directions, traffic,
   weather, empty result and error responses.
2. Score tests prove weight totals, deterministic rounding, low-confidence
   handling, missing capital inputs, and the prohibition on absolute footfall
   claims.
3. Desktop component tests cover empty, loading, partial, error, and completed
   assessment states.
4. A manual end-to-end run uses the configured Baidu MCP against a real address
   and confirms that source timestamps, POI evidence, score inputs, and AI
   report citations remain visible.

## Deferred work

- Licensed historical footfall/mobility data.
- Historical climate normals and longer-term weather risk.
- Rent comparables, zoning, lease parsing and automatic estimate of fit-out
  costs.
- Persistent assessment history, exportable PDF, collaboration and approval.
- High-accuracy interactive map rendering and live visual overlays.

## Success criteria

- A user can compare at least two real addresses without exposing an API key.
- Each score contains inspectable inputs and a confidence level.
- The report distinguishes observed evidence, proxies, manual values and
  missing data.
- The application returns a useful partial assessment when one data source is
  unavailable.
- The page never presents demonstration POIs or invented human-flow numbers as
  live data.
