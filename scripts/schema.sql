-- Steam 项目数据库表结构（SQLite）
-- 口径：好评率 = positive/(positive+negative)；owners 取区间中值；price 为美元

CREATE TABLE IF NOT EXISTS games (
    appid INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    developer TEXT,
    publisher TEXT,
    positive INTEGER DEFAULT 0,
    negative INTEGER DEFAULT 0,
    positive_rate REAL,
    owners_min INTEGER,
    owners_max INTEGER,
    owners_mid INTEGER,
    price REAL,
    initial_price REAL,
    discount INTEGER DEFAULT 0,
    average_forever INTEGER,
    median_forever INTEGER,
    ccu INTEGER,
    genres TEXT,
    release_year INTEGER,
    -- v2：Metacritic 评分（市场分析）与发售前可得特征（模型）
    metacritic INTEGER DEFAULT 0,
    achievements INTEGER DEFAULT 0,
    windows INTEGER DEFAULT 0,
    mac INTEGER DEFAULT 0,
    linux INTEGER DEFAULT 0,
    categories TEXT,
    languages_count INTEGER DEFAULT 0,
    required_age INTEGER DEFAULT 0,
    -- v3：详情展示（简介/官网/DLC 数）与 AI 披露分析（uses_ai=1 表示开发商披露使用 AI）
    about_the_game TEXT,
    website TEXT,
    dlc_count INTEGER DEFAULT 0,
    uses_ai INTEGER DEFAULT 0,
    ai_disclosure TEXT
);

CREATE TABLE IF NOT EXISTS game_tags (
    appid INTEGER NOT NULL,
    tag TEXT NOT NULL,
    tag_count INTEGER DEFAULT 0,
    PRIMARY KEY (appid, tag),
    FOREIGN KEY (appid) REFERENCES games(appid)
);

CREATE TABLE IF NOT EXISTS reviews (
    review_id TEXT PRIMARY KEY,
    appid INTEGER NOT NULL,
    steamid TEXT,
    voted_up INTEGER NOT NULL,
    timestamp INTEGER,
    playtime_forever INTEGER,
    review_text TEXT
);

CREATE TABLE IF NOT EXISTS review_summary (
    appid INTEGER NOT NULL,
    date TEXT NOT NULL,
    review_count INTEGER DEFAULT 0,
    positive_rate REAL,
    sentiment_score REAL,
    negative_keywords TEXT,
    positive_keywords TEXT,
    topics TEXT,
    PRIMARY KEY (appid, date)
);

CREATE INDEX IF NOT EXISTS idx_games_name ON games(name);
CREATE INDEX IF NOT EXISTS idx_games_positive_rate ON games(positive_rate);
CREATE INDEX IF NOT EXISTS idx_game_tags_tag ON game_tags(tag);
CREATE INDEX IF NOT EXISTS idx_reviews_appid ON reviews(appid);
CREATE INDEX IF NOT EXISTS idx_reviews_timestamp ON reviews(timestamp);
