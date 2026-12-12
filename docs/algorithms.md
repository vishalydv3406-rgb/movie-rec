# Algorithms and evaluation

## How discovery works

Archive IDs are stable TMDB IDs. The original notebook removed those IDs before fitting, so matching its pickle rows to remakes by title would be ambiguous. The rebuilt index stores ordered IDs and a sparse matrix together. Loading checks alignment and disables pickle deserialization. Publishing writes a temporary file then atomically replaces the previous index.

1. **Content** uses English stop-word filtering, unigram and bigram TF-IDF, sublinear term frequency and up to 50,000 features. Documents combine title, synopsis, tagline, genres and language. Plot terms act as keywords because the snapshot lacks a separate keyword field. The weighted, normalized centroid of signed interactions is compared to each normalized film vector.
2. **Collaborative** uses the 30 most similar positive-cosine neighbours among consenting accounts. The active account always influences its own vector. A pass scores −1, a favourite or love +1, a star rating (stars − 3) / 2, and a watched film without stronger feedback +0.25. Weighted neighbour votes are divided by total selected similarity. The service returns no neighbour names.
3. **Popularity** shrinks the TMDB mean toward 6 using 200 prior votes. The ranking feature is max(0, (adjusted mean − 5) / 4). New accounts with no neighbours still get a ranked list matching their filters.
4. **Hybrid** uses normalized content, collaborative and popularity weights. It excludes interacted, watched and saved films, applies year, runtime, genre and minimum-rating constraints, and adds 0.02 per matching preferred genre. Discovery strengths 0, 0.5 and 1 scale a bonus for unfamiliar genres, decades, languages and low vote counts. Explanations reference the closest positive film, shared preferences, runtime or neighbour support.
5. **Guest** uses a lighter weighted profile of genre, decade and language counts in the Streamlit session. It works without a running backend. The mystery card hides the title until the viewer asks for it.

With N films, Z sparse feature entries, U opted-in users and I interactions, one uncached ranking scans interactions in O(I), sorts neighbours in O(U log U) and computes sparse scores in approximately O(Z + N). Keeping the best K costs O(N log K). Explaining those K titles adds K small sparse comparisons against positive anchors. Memory scales with Z, I and N. The online method suits a portfolio-sized dataset. Larger installations should precompute neighbour candidates and avoid a full user scan on cache misses.

## Offline comparison

Use [MovieLens latest-small](https://grouplens.org/datasets/movielens/latest/) under its dataset terms. Citation — F. Maxwell Harper and Joseph A. Konstan, *The MovieLens Datasets: History and Context*, ACM TiiS, 2015. Keep the raw data out of Git. This run used the archive fingerprint recorded in [evaluation.json](evaluation.json).

```bash
python -m backend.ml
curl -fL https://files.grouplens.org/datasets/movielens/ml-latest-small.zip -o .local/ml-latest-small.zip
python -m scripts.evaluate
```

Join links by TMDB ID and restrict all models to the same 9,543 movies. For each viewer sort interactions by time then film ID. Use the first 80% for training and the remainder for evaluation. Treat unseen holdout ratings of at least four stars as relevant. There were 610 training profiles, 80,012 training ratings and 590 eligible evaluation users. Use Close matches with no preference filters. No MovieLens profiles are imported into Matinée accounts.

| Method at K = 10 | Precision | Recall | F1 | MAP | NDCG | Coverage | Diversity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Popularity | .0447 | .0385 | .0333 | .0269 | .0592 | .0048 | .6897 |
| Content | .0141 | .0158 | .0119 | .0080 | .0193 | .1462 | .5615 |
| Collaborative | .0927 | .0909 | .0725 | .0592 | .1183 | .0290 | .7727 |
| Hybrid | .0920 | .0833 | .0701 | .0601 | .1189 | .0244 | .7487 |

Precision and recall divide hits by K and by relevant count, respectively. F1 is averaged across users. AP divides summed precision at hits by the smaller of K and relevant count. NDCG discounts binary relevance by log₂(rank + 1). Coverage counts distinct recommended films divided by the candidate count. Diversity averages pairwise genre Jaccard distance, skipping empty unions.

The hybrid’s lead over collaborative filtering on NDCG is small. Collaborative filtering has higher recall and content covers more of the catalog. The protocol uses per-user time splits, with possible later neighbour data and aggregate snapshot votes. Unrated titles are unobserved. These results do not establish a statistically significant improvement or predict satisfaction. No online experiment has been run.

## Planning a movie night

The opener is fixed. Reserve its runtime and (film count − 1) intermissions. Reject missing runtimes, duplicates and candidates outside the selected filters. If shared genre is required, solve once per opening genre and keep the strongest feasible programme. This ensures a common genre across the entire evening.

Each additional film contributes its vote-adjusted rating plus 0.15 per genre shared with the opener. When grouping is enabled, an opener franchise match adds one point. For each runtime keep at most the required number of highest-value candidates. Discard an item when enough cheaper or equally costly items score at least as well to replace it in any solution.

- **Quick picks** takes the highest remaining value that fits. If it gets stuck it checks the shortest feasible selection. The result may be suboptimal.
- **Best fit** uses descending cardinality updates for 0/1 knapsack. State (count, minutes) holds the maximum summed score and selected IDs. Descending count prevents reusing a film. Only complete programmes are eligible.
- **Order** follows nearest-neighbour edges on the selected films, preferring the same collection when enabled, then genre Jaccard similarity and rating. This ordering heuristic does not guarantee the maximum-weight path.

For G opening genres, C eligible candidates per group, T distinct runtimes, M retained candidates, S additional slots and B minutes, pruning costs O(G × (C log(S+1) + T log T + T S² log(S+1))) including maintenance of short top lists. Greedy selection adds O(G M log M). Knapsack uses O(G M S B) transitions and O(S B) states. Copying short paths adds at most a factor S to transition time and storage. Here S ≤ 5 and B ≤ 1,440. Greedy sequencing needs O(S²) edge comparisons. Genre set sizes are treated as bounded.
