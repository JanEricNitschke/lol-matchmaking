# Matchmaking Queue-Time Model

This document describes the steady-state role-allocation model used to estimate
League of Legends queue times from the configured role-preference distribution
and off-role caps.

## 1. Population and variables

There are five roles:

$$
R = \{\text{Top}, \text{Jungle}, \text{Mid}, \text{ADC}, \text{Support}\}
$$

A **role profile** is an ordered pair $j = (p_j, s_j)$ with $p_j \neq s_j$,
where $p_j$ is the primary role and $s_j$ is the secondary role. There are
$5 \times 4 = 20$ profiles.

Each profile $j$ has a configured population percentage $\pi_j$ and population
fraction:

$$
w_j = \frac{\pi_j}{100}, \qquad \sum_j \pi_j = 100, \qquad \sum_j w_j = 1
$$

`w_j` describes the fixed fraction of the whole player population with
preference profile `j`. In the JSON config, each primary role first gives its
overall `primary_percent`, then a `secondaries` object with percentages relative
to that primary role (summing to `100` within each primary). The joint profile
percentage is the product:

$$
\pi_{p,s} = \frac{\pi_p \cdot \pi_{s \mid p}}{100}
$$

Every joint profile percentage must be at least `0.1%`, so all 20 profiles are
active and every `w_j` is positive.

### Assignment variables

For each profile `j`, a player can be assigned to five category entries:

- primary role `p_j` (outcome `primary`)
- secondary role `s_j` (outcome `secondary`)
- each of the other three roles (outcome `autofill`)

Let `z_(j,a) >= 0` be the per-game-duration play intensity for assignment
category `a`. Its sum is the profile play fraction:

$$
u_j = \sum_{a} z_{j,a}
$$

Because a player can play at most one game per game-duration:

$$
\sum_a z_{j,a} \le 1
$$

`w_j` gives the fixed population share of profile `j`; `u_j` is the endogenous
rate at which a player of profile `j` gets into a game per game-duration.

### Concrete example: profile `(Top, Mid)`

Suppose the config has `role_preferences.top.mid = 6.5`, so:

$$
w_{\text{Top/Mid}} = \frac{6.5}{100} = 0.065
$$

meaning 6.5% of all players queue with primary Top and secondary Mid.

This profile has five assignment variables:

| Assignment | Variable |
|---|---|
| primary Top | $z_{(Top,Mid), (\text{primary},Top)}$ |
| secondary Mid | $z_{(Top,Mid), (\text{secondary},Mid)}$ |
| autofill Jungle | $z_{(Top,Mid), (\text{autofill},Jungle)}$ |
| autofill ADC | $z_{(Top,Mid), (\text{autofill},ADC)}$ |
| autofill Support | $z_{(Top,Mid), (\text{autofill},Support)}$ |

Their sum is the play fraction of Top/Mid players:

$$
u_{\text{Top/Mid}} =
z_{\text{primary Top}} +
z_{\text{secondary Mid}} +
z_{\text{autofill Jungle}} +
z_{\text{autofill ADC}} +
z_{\text{autofill Support}}
$$

`w = 0.065` is the share of players who queue Top/Mid; `u` is the rate at which
those players get games.

For example, suppose the solution assigns:

| Variable | Value |
|---|---:|
| primary Top | 0.60 |
| secondary Mid | 0.15 |
| autofill Jungle | 0.03 |
| autofill ADC | 0.01 |
| autofill Support | 0.01 |

Then `u_(Top/Mid) = 0.80`:

- each Top/Mid player plays 0.8 games per game-duration;
- average cycle time is `1 / 0.8 = 1.25` game-durations;
- average queue wait is `0.25` game-durations = `0.25 * 30 = 7.5` minutes
  when `game_duration_minutes = 30`;
- the population-wide Top/Mid player-game rate is
  `w * u = 0.065 * 0.80 = 0.052` player-games per game-duration.

The role shares among games played by Top/Mid players are:

$$
\text{role share}_{j,r}
= 100 \cdot \frac{\sum_{a:\,\text{role}(a)=r} z_{j,a}}{u_j}
$$

For the example: Top `75%`, Mid `18.75%`, Jungle `3.75%`, ADC `1.25%`,
Support `1.25%` (total `100%`).

Outcome shares follow from the same values: primary outcome is the share of the
profile's primary role, secondary outcome is the share of the profile's
secondary role, and autofill outcome is the sum of the three autofill role
shares. For the example: primary `75%`, secondary `18.75%`, autofill `6.25%`.

## 2. Queue time and time shares

In a closed steady state, profile `j`'s players start games at rate `u_j` games
per game-duration. One game-duration is spent playing, so average waiting time
per queue cycle is:

$$
W_j^{\text{games}} = \frac{1}{u_j} - 1
$$

$$
W_j^{\text{minutes}} =
\left(\frac{1}{u_j} - 1\right) \cdot L
$$

where `L` is `game_duration_minutes`.

The fraction of time a profile `j` player spends in game is `u_j`, and the
fraction of time spent queued is `1 - u_j`. The population-average fraction of
time spent in game is:

$$
G = \sum_j w_j u_j
$$

Thus `G = 0.8` means that, averaged over the population, players spend `80%` of
their time in game and `20%` of their time queued. The matches formed per
game-duration are `G / 10`.

## 3. Assignment constraints

### 3.1 Role demand

Every match has two players for each of the five roles, so each role receives
one fifth of all player-games:

$$
\sum_{j,a:\,\text{role}(a)=r} w_j z_{j,a}
= \frac{1}{5} G
\qquad \forall r \in R
$$

Each term `w_j * z_(j,a)` is the actual player-game rate contributed by profile
`j` to assignment `a` across the whole population: population fraction `w_j`
multiplied by per-player play intensity `z_(j,a)`.

For `Top`, the equation expands into three contributor classes:

$$
\begin{aligned}
\frac{1}{5} G ={}&
\sum_{\substack{j:\\ p_j=\text{Top}}}
w_j z_{j,(\text{primary},\text{Top})} \\
&+ \sum_{\substack{j:\\ s_j=\text{Top}}}
w_j z_{j,(\text{secondary},\text{Top})} \\
&+ \sum_{\substack{j:\\ \text{Top}\notin\{p_j,s_j\}}}
w_j z_{j,(\text{autofill},\text{Top})}
\end{aligned}
$$

The three classes are:

- profiles with primary Top contributing through their primary-assignment
  variable;
- profiles with secondary Top contributing through their secondary-assignment
  variable;
- profiles whose primary and secondary roles exclude Top contributing through
  their autofill-Top variable.

Concrete contributors for `Top`:

- `(Top, Mid)` assigned primary Top contributes
  `w_(Top/Mid) * z_((Top,Mid),(primary,Top))`. Its other four variables
  contribute to Mid, Jungle, ADC, and Support equations according to their
  assigned roles.
- `(Jungle, Top)` assigned secondary Top contributes
  `w_(Jungle/Top) * z_((Jungle,Top),(secondary,Top))`.
- `(Mid, Support)` assigned autofill Top contributes
  `w_(Mid/Support) * z_((Mid,Support),(autofill,Top))`.

Example with `G = 0.8`: role demand is `0.16` player-games per game-duration for
every role. Illustrative Top terms:

| Source | Weight `w_j` | Assignment intensity | Contribution |
|---|---:|---:|---:|
| `(Top, Mid)` primary Top | 0.065 | 0.60 | 0.039 |
| `(Jungle, Top)` secondary Top | 0.041 | 0.10 | 0.0041 |
| `(Mid, Support)` autofill Top | 0.0597 | 0.10 | 0.00597 |
| all remaining Top assignments | — | — | 0.11093 |
| **Total Top demand** | | | **0.16** |

The other four role equations have the same structure with their contributor
classes. Summing the five role equations counts each player-game once and
produces the identity `G = G`; four independent role equations describe the
role balance.

### 3.2 Secondary and autofill caps

Let `s` be `avg_secondaries_per_match` and `a` be `avg_autofills_per_match`.
These are maximum average allowances per match. Their shares of player-games
are:

$$
q_s = \frac{s}{10}, \qquad q_a = \frac{a}{10}
$$

The cap constraints are:

$$
\sum_{j,a:\,\text{outcome}(a)=\text{secondary}} w_j z_{j,a}
\le q_s G
$$

$$
\sum_{j,a:\,\text{outcome}(a)=\text{autofill}} w_j z_{j,a}
\le q_a G
$$

Actual secondary and autofill assignments can fall below these maxima; the
solver selects the level that minimizes average queue time while respecting the
caps. Primary assignments account for the remaining player-games.

Example: with `s = 0.9` and `a = 0.1`, secondary assignments can be at most 9%
of all player-games and autofill assignments at most 1%. For `G = 0.8`, the
caps are 0.072 secondary player-games and 0.008 autofill player-games per
game-duration.

## 4. Optimization objective

Define the profile play fractions `u_j = sum_a z_(j,a)` and the objective:

$$
F(z) = \sum_j \frac{w_j}{u_j}
= \sum_j \frac{w_j}{\sum_a z_{j,a}}
$$

`F(z)` is the population-weighted average cycle length in game-durations. The
population-weighted average queue wait is `(F(z) - 1) * L`, since
`sum_j w_j = 1`. Minimizing `F(z)` therefore minimizes average queue time.

With `s = 0` and `a = 0`, the role constraints determine a single bottleneck
pattern directly. With positive off-role caps, many assignment matrices `z`
satisfy the role equations and off-role caps while producing different profile
play fractions `u_j` and different queue times. The general model chooses the
feasible assignment minimizing `F(z)`: a convex optimization problem because
each term `w_j / u_j` is convex for `u_j > 0` and the constraints are linear.

Differentiate with respect to a specific assignment variable `z_(j,a)`:

$$
F(z) = \sum_k \frac{w_k}{\sum_b z_{k,b}}
$$

$$
\frac{\partial F}{\partial z_{j,a}}
= w_j \cdot \frac{-1}{\left(\sum_b z_{j,b}\right)^2}
= -\frac{w_j}{u_j^2}
$$

Each assignment variable enters solely through its profile sum `u_j`, so all
five assignment variables of profile `j` share the same gradient.

Example: for Top/Mid with `w = 0.065` and `u = 0.80`:

$$
\frac{\partial F}{\partial z_{\text{Top/Mid},a}}
= -\frac{0.065}{0.80^2}
= -0.1015625
$$

### 4.1 Off-role tie-breaks within a queue-time tolerance

Let `T` be `overall_queue_time_tolerance_minutes` and let
`tau = T / L` be the same allowance in game-durations. Define the population
player-game rate, autofill rate, and secondary rate:

$$
G(z) = \sum_j w_j u_j, \qquad
A(z) = \sum_{j,a:\,\text{outcome}(a)=\text{autofill}} w_j z_{j,a}, \qquad
S(z) = \sum_{j,a:\,\text{outcome}(a)=\text{secondary}} w_j z_{j,a}
$$

The off-role quantities optimized are shares of total player-games, `A(z) / G(z)`
and `S(z) / G(z)`, not absolute rates. The optimization uses four stages:

1. **Queue time:** find `F* = min F(z)`, giving baseline average queue time
   `W* = (F* - 1) * L`.
2. **Autofill share:** within the tolerance band
   `F(z) <= F* + tau` (equivalently `W_avg(z) <= W* + T`), minimize `A(z) / G(z)`.
   Its minimum is `r_A*`. If `a` denotes the linear coefficient vector of `A`
   and `g` the linear coefficient vector of `G` (`a_(j,a) = w_j` on autofill
   columns and `0` elsewhere, `g_(j,a) = w_j` everywhere), the analytic
   gradient is:
   $$
   \nabla \frac{A(z)}{G(z)}
   = \frac{a - (A(z)/G(z))\,g}{G(z)}
   $$
3. **Secondary share:** within the same tolerance band and with
   `A(z) / G(z) <= r_A*`, minimize `S(z) / G(z)`. Its minimum is `r_S*`. Once
   `r_A*` is fixed, the autofill condition is linear:
   $$
   A(z) - r_A^* G(z) \le 0
   $$
   and the secondary condition is handled analogously:
   $$
   S(z) - r_S^* G(z) \le 0
   $$
   The implementation adds a small numerical allowance of `1e-9` to each
   fixed share bound.
4. **Queue time again:** keep the tolerance band and both minimal off-role
   share bounds, then minimize `F(z)` again. This prevents unused tolerance from
   appearing as unnecessary extra queue time.
5. **Secondary smoothing:** hold every profile play fraction `u_j` and the total
   autofill rate fixed at their Stage 4 values, so every profile queue time and
   the overall queue time stay unchanged. Then minimize the concentration of
   secondary assignments across profiles:
   $$
   \sum_j \left(w_j z_{j,\text{secondary}}\right)^2
   $$
   This spreads secondary assignments across profiles within the secondary cap.
   Spreading can use more total secondary assignments than the sparse minimum,
   but never changes queue times or autofill usage. If this tie-break solver
   fails, the Stage 4 assignment is kept.

Autofill carries higher priority than secondary within the allowed queue-time
band. Tightening `T` to zero gives the strict lexicographic order
`queue time -> autofill share -> secondary share`; increasing `T` permits more
queue-time slack for reducing off-role shares, while Stage 4 restores the
lowest queue time compatible with those shares.

Example with the current config and `T = 1` minute: the unconstrained queue-time
optimum has zero queue wait; using the 1-minute tolerance reduces off-role
shares to the minimum needed for role balance, reaching an average queue time
of `1.0` minute with autofill eliminated. Stage 5 then spreads the secondary
assignments across more profiles without changing any queue time; this uses
more secondary assignments than the sparse minimum while staying below the
configured cap. With a much larger tolerance, the off-role shares reach their
minimum before the full tolerance is consumed, and Stage 4 keeps the resulting
queue time below the tolerance limit.

## 5. Assignment structure

```mermaid
graph LR
    P["Profile (Top, Mid), population w = 0.065"] --> PR["primary: Top"]
    P --> SE["secondary: Mid"]
    P --> AU["autofill: Jungle / ADC / Support"]
    PR --> RO["Role totals: 20% of player-games each"]
    SE --> RO
    AU --> RO
    PR --> QC["Secondary/autofill caps"]
    SE --> QC
    AU --> QC
```

## 6. Output transformation

For profile `j`:

- **Queue time:**
  $$
  W_j = \left(\frac{1}{u_j} - 1\right) L
  $$
- **Assigned role share** for role `r`:
  $$
  \text{share}_{j,r} = 100 \cdot \frac{\sum_{a:\,\text{role}(a)=r} z_{j,a}}{u_j}
  $$
- **Population percent:** `pi_j`
- **Overall average queue time:**
  $$
  \bar{W} = \sum_j \frac{\pi_j}{100} W_j
  $$
- **Actual average off-role assignments per match:**
  $$
  \text{secondaries per match} = 10 \cdot \frac{S(z)}{G(z)},
  \qquad
  \text{autofills per match} = 10 \cdot \frac{A(z)}{G(z)}
  $$
  Their shares of player-games are `S(z) / G(z)` and `A(z) / G(z)`.

Role shares per profile total `100%`; overall population percentages total
`100%`. Outcome shares follow from the assigned-role shares using the profile's
primary and secondary roles.

## 7. Reduction to the primary-only case: `s = a = 0`

Setting both off-role caps to zero turns the cap inequalities into:

$$
\sum_{j,a:\,\text{outcome}(a)=\text{secondary}} w_j z_{j,a} \le 0,
\qquad
\sum_{j,a:\,\text{outcome}(a)=\text{autofill}} w_j z_{j,a} \le 0
$$

Combined with `z_(j,a) >= 0`, every secondary and autofill variable is forced
to zero. Only primary-role assignment variables remain active.

Let `P_r` be the total population fraction of profiles with primary role `r`:

$$
P_r = \sum_{j:\,p_j=r} w_j
$$

and let `P_min = min_r P_r`. The role demand for role `r` becomes:

$$
P_r u_r = \frac{G}{5}
$$

The capacity constraint `u_r <= 1` gives `G <= 5 * P_min`. Because the
objective decreases as play fractions increase, the optimum binds the
bottleneck role at `u = 1`, giving:

$$
G = 5 P_{\min}, \qquad u_r = \frac{P_{\min}}{P_r}
$$

The queue wait for primary role `r` is:

$$
W_r = \left(\frac{P_r}{P_{\min}} - 1\right) L
$$

with zero wait for the least-popular primary role and waiting proportional to
`P_r / P_min - 1` for all others.

Using the current configuration's primary totals:

| Primary role | `P_r` | Optimal play fraction `u_r` | Queue wait (min) |
|---|---:|---:|---:|
| Top | 0.2000 | 0.8505 | 5.273 |
| Jungle | 0.1701 | 1.0000 | 0.000 |
| Mid | 0.2598 | 0.6547 | 15.820 |
| ADC | 0.2000 | 0.8505 | 5.273 |
| Support | 0.1701 | 1.0000 | 0.000 |

With `P_min = 0.1701`, the formula gives `G = 0.8505`, Mid wait
`(0.2598 / 0.1701 - 1) * 30 = 15.820` minutes, Top/ADC wait `5.273` minutes,
and Jungle/Support wait `0` minutes. The general optimization model with
`s = a = 0` reproduces these values.

## 8. Assumptions and scope

- Closed-population steady state: players cycle between queueing and playing
  games.
- All 20 role profiles stay in the fixed matrix dimensions with positive
  population weights. Every profile percentage must be at least `0.1%`.
- `avg_secondaries_per_match` and `avg_autofills_per_match` are enforced as
  maximum average caps on player-game assignments; actual usage can be lower.
- `overall_queue_time_tolerance_minutes` bounds the allowed increase in
  population-weighted average queue time used to minimize autofill share and
  then secondary share; queue time is minimized again afterwards subject to
  those minimal off-role shares.
- The final secondary-smoothing tie-break preserves queue times and autofill
  usage while spreading secondary assignments across profiles within the
  secondary cap; it may increase total secondary usage relative to the sparse
  minimum.
- Autofill assigns roles outside the profile's primary and secondary roles.
- Model scope: role preferences, role assignment, caps, and queueing times.
- When multiple optimal assignment matrices produce the same profile play
  rates, the solver returns one optimal assignment.
