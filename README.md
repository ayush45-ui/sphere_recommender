# sphere_recommender

# Sphere Recommender

Suggests "spheres" a user might like to join, practised on MovieLens latest-small
(movie = sphere, rating = "user joined"). 610 users, 9,724 rated movies, 100,836 joins.

## How to run
1. Download `ml-latest-small.zip` from https://grouplens.org/datasets/movielens/latest/
2. Put `ratings.csv` and `movies.csv` in a `data/` folder.
3. `pip install -r requirements.txt`
4. `python recommender.py` (takes about 3 minutes)

## How I tested
For every user, the latest 20% of joins are hidden. Each model suggests 10 spheres and we check
how many were really joined. The split is by time, so a user's own future is not used to train.
(It is per user, not one global date, so other users' later joins can still be seen.)

The re-rankers learn from a second split made inside the training data, so test data is never
used for training. Settings were chosen by hand and not tuned.

## Models
- **Popularity (baseline):** everyone gets the most joined spheres.
- **Item-KNN:** suggests spheres similar to the ones you joined (similar = joined by the same people).
- **EASE:** learns a table of how strongly each sphere points to every other sphere.
- **Random Forest and XGBoost re-rankers:** EASE picks 200 candidates, then the model re-orders them
  using EASE score, KNN score, genre match, popularity, recent popularity, user activity and EASE rank.

## Results

| Model | Precision@10 | Recall@10 | NDCG@10 | HitRate@10 | Coverage |
|---|---|---|---|---|---|
| Popularity | 0.0748 | 0.0389 | 0.0885 | 0.390 | 98 |
| Item-KNN | 0.1080 | 0.0614 | 0.1201 | 0.512 | 765 |
| EASE | 0.1195 | 0.0675 | 0.1303 | 0.549 | 580 |
| Random Forest | 0.1259 | 0.0761 | 0.1383 | 0.589 | 761 |
| XGBoost | 0.1275 | 0.0769 | 0.1384 | 0.592 | 812 |

Precision = share of the 10 suggestions that were right. Recall = share of hidden joins found.
NDCG = rewards right answers placed higher. HitRate = users with at least one right suggestion.
Coverage = how many different spheres get suggested.

XGBoost has about 70% higher Precision@10 than the baseline. It is only slightly ahead of
Random Forest, too little to call a clear winner from one split.

## The three questions

### 1. What to suggest to a brand-new user?
We know nothing about them, so suggest spheres that are popular recently. At sign-up, ask them to pick
a few interests and filter the list by those (`recommend_new_user`). After a few joins, switch to the
personal model. This part is not measured here.

### 2. How to suggest a brand-new sphere nobody has joined?
It has no joins, so use what it is about (here: genres) and show it to users who may be interested.
I hid 10% of spheres (only ones with 5+ joins) and picked 50 users for each:

| Method | Share of picked users who really joined |
|---|---|
| Random users | 4.0% |
| Genre match | 7.4% |
| Most active users | 19.4% |
| Genre match x activity | 19.4% |

Genre match beats random, but **adding it to user activity gave no improvement**. Genres are too broad.
Better options to try: sphere descriptions turned into text embeddings (numbers that capture meaning),
the creator's followers, and showing new spheres to a small group first to collect early joins.
This test uses all dates, so it is a rough check rather than a forecast.

### 3. How to use friends in each sphere?
Friends are a strong hint that is worth testing. Add features such as number of friends in the sphere,
share of friends in it, how recently they joined and how close they are to you, and let XGBoost learn
how much they matter. Friends' spheres can also be a source of candidates, which helps new users too.
The UI can show "3 of your friends are here".

MovieLens has no friend data, so `friend_boost` is only an untested sketch and is not part of the results.

## Limitations
- Small dataset, and a movie rating is not really the same as joining a group.
- A rating's time is when it was entered, not when the movie was watched.
- One split, no tuning.



##analysis of twitter "For You" algorithm


Twitter's "For You" feed narrows hundreds of millions of posts down to a few in stages. First, it collects about 1,500 possibly relevant tweets, on average half from accounts you follow (called "In-Network") and half from accounts you don't ("Out-of-Network"). For people you follow, a model called Real Graph estimates how likely you are to interact with each author. To find posts from others, Twitter looks at what people you follow or people similar to you engage with. It also uses SimClusters, which groups users and tweets into about 145,000 interest communities. Next, a neural network (a model that learns patterns from data) with about 48 million parameters (numbers it adjusts while learning) predicts how likely you are to like, retweet or reply to each tweet, and ranks them by these predictions. Finally, rules and filters keep the feed balanced and varied, and ads and follow suggestions are mixed in. According to Twitter, this whole process takes under 1.5 seconds on average. What I found most interesting is that the feed isn't one single "algorithm" but many systems working together. It also made me realise that our own likes and replies shape what we see next. This describes the 2023 release, and X has since published a newer version that relies on a Grok-based AI model.

References
Twitter Engineering, "Twitter's Recommendation Algorithm" (2023):
https://blog.twitter.com/engineering/en_us/topics/open-source/2023/twitter-recommendation-algorithm
Twitter's 2023 code repository:
https://github.com/twitter/the-algorithm
X's newer For You code:
https://github.com/xai-org/x-algorithm
gHacks, "How the X (Twitter) Algorithm Works":
https://www.ghacks.net/2023/04/03/twitter-algorithm-public-how-it-works/


    
