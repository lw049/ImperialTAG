# CIVE70120 curriculum upgrade — shared API contract

This contract was written for the parallel CIVE70120 curriculum work (branch
`feat/cive70120-curriculum`); the current checkout is `feat/bicycle-mode` at
`v2.0.1`.  The API rules below still apply.  During that parallel work each
subagent owned EXCLUSIVE files: never edit a file owned by another subagent, and
never run git commands that change state (no commit, checkout, stash, reset).

## Conventions

- GBP, 2026 prices; costs in generalised-cost units unless a docstring says
  otherwise.  Plain `numpy`/stdlib only (networkx already a dependency).
- Curriculum settings are read from
  `scenario["assumptions"].get("curriculum", {})` with `.get(key, default)`;
  defaults live in `config.DEFAULT_ASSUMPTIONS["curriculum"]`.
- New behaviour must be opt-in or additive: keep the existing public
  functions' signatures/return shapes working, because the current test suite
  must keep passing.
- Every public function gets a one-line docstring naming the CIVE70120 concept.
- No new third-party dependencies.

## SA-DemandCore owns `distribution.py`, `generalised_cost.py`, `assignment.py`

### `distribution.py` additions

```python
CAR_OWNERSHIP_BANDS = ("0", "1", "2+")
INCOME_STRATA = ("low", "mid", "high")

def household_strata(zones: list[dict]) -> dict[str, dict[tuple[str, str], float]]:
    """N_{i,h}: households in zone i by (car-ownership band, income stratum)."""

def category_analysis(zones: list[dict], values: dict, purpose: str = "commute",
                      telework_share: float = 0.0) -> dict:
    """Category analysis T_i^p = sum_h N_{i,h} * R_h^p, with a tele-working
    (virtual activity) lever that removes a share of commute trips."""
    # returns {"origin_totals": np.ndarray, "by_stratum": {stratum: np.ndarray},
    #          "trip_rates": {stratum: float}, "telework_share": float,
    #          "virtual_trips": float, "purpose": str}

def deterrence(cost, kind: str = "exponential", beta: float = 0.1,
               alpha: float = 1.0, gamma: float = 1.0) -> np.ndarray:
    """Deterrence f(c): exp(-beta*c) | c**-alpha | c**gamma * exp(-beta*c) (Tanner)."""

def doubly_constrained_gravity_deterrence(O, D, cost, kind="exponential",
                                          beta=0.1, alpha=1.0, gamma=1.0,
                                          tol=1e-10, max_iter=2000) -> BalanceResult:
    """Doubly-constrained gravity with a selectable deterrence function; the
    destination beta stays separate from the mode-split lambda."""

def estimate_od_matrix(link_counts, path_incidence, prior, weights=None,
                       max_iter=100, tol=1e-6) -> dict:
    """Constrained GLS/IPF inverse-OD estimation matching V_obs_a = sum_ij T_ij p_ij^a.
    path_incidence is (n_links, n_od_pairs); returns
    {"matrix", "link_counts", "max_error", "iterations", "converged"}."""
```

`build_demand` keeps its current numbers by default.  When
`curriculum["category_analysis"]` is true it uses `category_analysis` origins
(with `curriculum["telework_share"]`) and `curriculum["deterrence"]` selects the
gravity deterrence (default `"exponential"` with `gravity_lambda`).
`DemandResult.purposes[p]` gains `"category"` and `"deterrence"` diagnostic keys
(inside the JSON-safe part, not under `"arrays"`).

### `generalised_cost.py` additions

```python
def composite_cost_gamma(mode_costs: dict[str, float], lam: float, beta: float,
                         gamma: float = 1.0) -> float:
    """Generalised logsum impedance with a Tanner-type cost transformation."""
```

Keep `composite_cost` unchanged.

### `assignment.py` (new file)

```python
@dataclass
class Link:
    id: str
    tail: str
    head: str
    t0: float          # free-flow time (min)
    capacity: float    # veh/h
    alpha: float = 0.15
    gamma: float = 4.0

def bpr_time(flow, t0, capacity, alpha=0.15, gamma=4.0) -> np.ndarray:
    """BPR travel time t_a(v) = t0 * (1 + alpha * (v/C)**gamma)."""

def bpr_marginal_time(flow, t0, capacity, alpha=0.15, gamma=4.0) -> np.ndarray:
    """Marginal cost t_a(v) + v * t_a'(v) for the System Optimal problem."""

def path_link_incidence(paths: list[list[str]], link_ids: list[str]) -> np.ndarray:
    """(n_links, n_paths) 0/1 matrix from link-id paths."""

def network_load(path_incidence: np.ndarray, path_flows: np.ndarray) -> np.ndarray:
    """Link flows v_a = sum_p p_ap * h_p."""

def frank_wolfe(links: list[Link], paths: list[list[str]], od_flows,
                objective: str = "ue", max_iter: int = 200,
                tol: float = 1e-6) -> dict:
    """Beckmann MP1 User Equilibrium (objective='ue') or MP2 System Optimal
    (objective='so') by Frank-Wolfe: all-or-nothing on times/marginal costs +
    1-D bisection line search on the convex objective.
    Returns {"objective", "link_flows", "link_times", "total_time", "total_cost",
             "iterations", "gap", "converged", "objective_value"}."""

def price_of_anarchy(ue_result: dict, so_result: dict) -> dict:
    """{"ue_total_time", "so_total_time", "poa", "efficiency_loss_pct"}."""

def build_od_network(zones: list[dict], cost_matrix, k: int = 2,
                     speed_kmh: float = 30.0) -> dict:
    """Derive a link network + shortest-path OD paths from zone geometry and a
    cost matrix: {"links": [Link], "paths": [list[str]], "od_flows": np.ndarray,
    "od_pairs": [(i,j)]}.  Used by model.py for the WP1/WP2 comparison."""
```

UE gap = (TSTT - SPTT) / TSTT with SPTT from all-or-nothing on current times.
SO gap = (mc·v - mc·y) / (mc·v) with y the all-or-nothing load on marginal cost.
Line search: bisect the derivative of the objective on s in [0, 1] (50 steps).
`total_cost` == `total_time` == sum(v_a * t_a) for both objectives, so the
WP2 <= WP1 assertion is meaningful.

## SA-ManheimLUTM owns `spatial.py`, `lutm.py`, `data_pipeline.py`

### `spatial.py` additions

```python
def log_sum_accessibility(origin_ids, dest_ids, utility, theta, beta=None) -> dict[str, float]:
    """Log-sum accessibility A_i = (1/beta) * ln(sum_j exp(theta * U_ij))
    (15-minute-city style).  beta defaults to theta; numerically stable."""

def cumulative_opportunity(origin_ids, dest_ids, costs, opportunities,
                           threshold_min: float = 30.0,
                           boundary_epsilon: float = 0.5) -> dict:
    """Cumulative-opportunity accessibility within a threshold.  Flags the
    threshold discontinuity: {"access": {i: value}, "threshold_min",
    "boundary_pairs": int, "discontinuity_flag": bool, "note": str}."""
```

### `lutm.py` (new file)

```python
@dataclass
class ManheimState:
    year: int
    population: np.ndarray
    employment: np.ndarray
    od_matrix: np.ndarray
    costs: np.ndarray
    accessibility: np.ndarray

def manheim_short_term(demand_fn, supply_fn, od0, cost0,
                       max_iter=50, tol=1e-6) -> dict:
    """Short-term (V*, S*) equilibrium: iterate V = demand(S), S = supply(V).
    Returns {"od", "cost", "iterations", "converged", "residual"}."""

def spillovers(od, costs, service, beta=0.08) -> dict:
    """R = M(V,T), E = Q(V,T,S), U = G(V,S):
    R_i = sum_j V_ij exp(-beta T_ij); E_j = S_j sum_i V_ij;
    U = sum_ij V_ij S_j exp(-beta T_ij)."""

def land_use_update(population, employment, accessibility,
                    pop_elasticity=0.15, emp_elasticity=0.10,
                    preserve_totals=True) -> tuple[np.ndarray, np.ndarray]:
    """A_{t+1} = L(A_t, V_t, S_t): zonal population/employment react to
    accessibility; with preserve_totals the control totals are held fixed."""

def run_lutm(zones: list[dict], transport_fn, years: int = 5,
             pop_elasticity=0.15, emp_elasticity=0.10, beta=0.08) -> dict:
    """Multi-year Manheim LUTM loop.  transport_fn(zones) returns
    {"od": (n,n), "costs": (n,n), "accessibility": (n,), "service": (n,)}.
    Returns {"years": [ManheimState dict rows + spillovers], "final_zones",
    "converged", "summary"}."""
```

### `data_pipeline.py` additions

```python
UK_BBOX = (-8.65, 49.86, 1.77, 60.86)   # web.py already references this

def suggest_location(lon=None, lat=None, q=None) -> dict:
    """Nearest NaPTAN stop (cached dataset, fallback when absent) for a point or
    text query: {"lon", "lat", "query", "naptan": {"code","name","lon","lat",
    "stop_type","distance_m"} | None}.  tests/test_studio_api.py needs this."""

def conditional_mean_imputation(records: list[dict], target: str,
                                strata: tuple[str, ...] = ("car_ownership",),
                                fallback=None) -> tuple[list[dict], dict]:
    """Conditional-mean imputation of missing values by stratum
    (e.g. income by car-ownership), returning (filled records, diagnostics
    {"imputed", "stratum_means", "fallback_mean"})."""

def information_criteria(log_likelihood: float, n_params: int, n_obs: int) -> dict:
    """AIC = 2k - 2LL, BIC = k ln(n) - 2LL, plus log-likelihood."""
```

## SA-EMDSS owns `cba.py`, `model.py`, `reporting.py`

### `cba.py` additions

```python
def log_sum_cv(cost0, cost1, lam, beta=None, income=None,
               income_effect=0.0) -> np.ndarray:
    """Exact log-sum compensating variation:
    CV = (1/beta) [ln sum exp(-lam c1) - ln sum exp(-lam c0)], rows of cost
    arrays; beta defaults to lam.  income_effect > 0 scales the effective
    marginal utility of income by (1 + income_effect * income / reference)."""

def rule_of_half_comparison(T0, T1, cost0, cost1, lam, beta=None, income=None,
                            income_effect=0.0,
                            divergence_threshold=0.10) -> dict:
    """Exact CV vs rule-of-a-half 0.5*(T0+T1)*(GC0-GC1), flagging divergence
    under high pricing / income effects:
    {"cv", "rule_of_half", "divergence_pct", "flag", "reason"}."""

def declining_elasticity(cost, base_elasticity=-0.30, decay=0.5,
                         floor=-0.05, reference=1.0) -> np.ndarray:
    """Fouquet-style declining cost elasticity:
    eps(c) = floor + (base - floor) * exp(-decay * (c / reference - 1))."""

def smarter_weights(criteria: list[str], ranking: list[str] | list[int] | None = None) -> dict[str, float]:
    """SMARTER rank-order centroid weights w_r = (1/n) sum_{k=r..n} 1/k."""

def ahp_weights(pairwise: np.ndarray, criteria: list[str] | None = None,
                method: str = "eigenvector") -> dict:
    """AHP weights: {"weights": {...}, "consistency_ratio", "consistent"}.
    method='eigenvector' (expert mode, full matrix, CR < 0.1) or
    'geometric' (basic mode, multiplicative AHP row geometric means)."""

def mcda(criteria: list[str], scores: dict[str, dict[str, float]],
         weights: dict[str, float], method: str = "additive") -> dict:
    """Multi-criteria decision analysis:
    {"weights", "normalised_scores", "scores": {alt: float}, "ranking": [...]}."""

def emdss_appraisal(npv: dict, monte_carlo: dict,
                    mcda_inputs: dict | None = None) -> dict:
    """EM-DSS: combine CBA (NPV/BCR), FRA Monte Carlo CDF (P(BCR>1),
    P(BCR>2)) and MCDA (Basic SMARTER + multiplicative AHP, Expert full
    weight matrix)."""

def future_mobility_matrix(assumptions: dict | None = None) -> dict:
    """Multi-future scenario matrix (Hybrid Work, Shared/MaaS deadheading,
    CAVs reduced VTTS/sprawl, Micro-mobility) under 'Predict & Provide'."""

def stakeholder_alignment(stakeholders: list[dict] | None = None,
                          objectives: list[str] | None = None) -> dict:
    """Madrid-Plan-A style Stakeholder Alignment & Mitigation matrix mapped
    into the DfT 5-Case and AST reports."""
```

`monte_carlo` gains `prob_bcr_gt_2` and a `cdf` (sorted bcr points or
quantile grid) without breaking its current keys.  `appraise` keeps its current
top-level keys and adds: `"cv"`, `"emdss"`, `"future_mobility"`,
`"stakeholders"`, `"five_cases"`.

### `model.py`

Wire the curriculum into `run_model` additively:

- category analysis diagnostics (when enabled),
- accessibility method switch (`log_sum` default, `cumulative` alternative),
  keeping the existing Hansen `accessibility` block,
- Manheim/LUTM block when `curriculum["lutm_enabled"]`,
- WP1/WP2 assignment + Price of Anarchy on the commute OD matrix (unless
  `curriculum["assignment"] == "off"`), under key `"assignment"`,
- the appraisal already carries EMDSS.

The returned dict keeps every existing key; new keys are `"curriculum"` and
`"assignment"` (plus existing `"appraisal"` containing the rest).

### `reporting.py`

- `assemble_result(run)` exposes the new blocks (`emdss`, `cv`,
  `future_mobility`, `stakeholders`, `assignment`, `curriculum`).
- `render_report_markdown` / `report_html` gain a "CIVE70120 curriculum"
  section with: deterrence + assignment UE/SO/PoA, accessibility method,
  exact CV vs Rule-of-Half, MCDA basic/expert tables, FRA CDF probabilities,
  future-mobility matrix, stakeholder alignment, and the DfT 5-case mapping.
- `build_ast(run)` adds rows for the new assessments (economy: CV; social:
  stakeholder alignment; management: MCDA) and `build_cases(run)` maps them
  into the five cases.

## SA-UI owns `static/*`, `web.py`, `tests/*`

- UI controls/views: Manheim/LUTM toggle, deterrence selector, WP1/WP2
  assignment view, Log-Sum vs Cumulative accessibility, Future Mobility
  matrix, EM-DSS MCDA (Basic SMARTER/AHP and Expert), Stakeholder Alignment
  matrix.  Toggles travel as `{"curriculum": {...}}` through
  `POST /api/evaluate` overrides (already supported by `apply_overrides`).
- New pytest coverage: WP1 convergence, WP2 <= WP1 cost, Category Analysis,
  Log-Sum CV vs Rule-of-Half, SMARTER/AHP weights, Conditional Mean
  Imputation, plus the UI/API views.
- Baseline fixes owned by SA-UI: `tests/test_design.py::test_no_external_network_references`
  (vendor `leaflet.js` comment URLs) must pass without weakening its intent.
- Run `python -m pytest -q --tb=short` until green and report the final counts.
