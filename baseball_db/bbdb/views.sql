-- Friendly views. Retrosheet stat tables carry several versions of the same line
-- (stattype value/official/lower/upper); these views use 'value' only, so sums are safe.

CREATE OR REPLACE VIEW retro.batting_seasons AS
SELECT b.id AS player_id, any_value(p.usename || ' ' || p.lastname) AS player,
       CAST(year(b.date) AS INTEGER) AS season, string_agg(DISTINCT b.team, '/') AS teams,
       count(DISTINCT b.gid) AS g, sum(b_pa) AS pa, sum(b_ab) AS ab, sum(b_r) AS r, sum(b_h) AS h,
       sum(b_d) AS doubles, sum(b_t) AS triples, sum(b_hr) AS hr, sum(b_rbi) AS rbi, sum(b_w) AS bb,
       sum(b_k) AS so, sum(b_hbp) AS hbp, sum(b_sf) AS sf, sum(b_sb) AS sb, sum(b_cs) AS cs,
       round(sum(b_h) / nullif(sum(b_ab), 0), 3) AS avg,
       round((sum(b_h) + coalesce(sum(b_w), 0) + coalesce(sum(b_hbp), 0))
             / nullif(sum(b_ab) + coalesce(sum(b_w), 0) + coalesce(sum(b_hbp), 0) + coalesce(sum(b_sf), 0), 0), 3) AS obp,
       round((sum(b_h) + sum(b_d) + 2 * sum(b_t) + 3 * sum(b_hr)) / nullif(sum(b_ab), 0), 3) AS slg
FROM retro.batting b LEFT JOIN retro.people p ON p.id = b.id
WHERE b.stattype = 'value' AND b.gametype = 'regular'
GROUP BY b.id, year(b.date);

CREATE OR REPLACE VIEW retro.pitching_seasons AS
SELECT b.id AS player_id, any_value(p.usename || ' ' || p.lastname) AS player,
       CAST(year(b.date) AS INTEGER) AS season, string_agg(DISTINCT b.team, '/') AS teams,
       count(DISTINCT b.gid) AS g, sum(p_gs) AS gs, sum(b.wp) AS w, sum(b.lp) AS l, sum(b.save) AS sv,
       sum(p_ipouts) AS outs, round(sum(p_ipouts) / 3, 1) AS ip, sum(p_h) AS h, sum(p_r) AS r, sum(p_er) AS er,
       sum(p_hr) AS hr, sum(p_w) AS bb, sum(p_k) AS so,
       round(27 * sum(p_er) / nullif(sum(p_ipouts), 0), 2) AS era,
       round(3 * (sum(p_w) + sum(p_h)) / nullif(sum(p_ipouts), 0), 3) AS whip
FROM retro.pitching b LEFT JOIN retro.people p ON p.id = b.id
WHERE b.stattype = 'value' AND b.gametype = 'regular'
GROUP BY b.id, year(b.date);

CREATE OR REPLACE VIEW retro.plays_named AS
SELECT b.usename || ' ' || b.lastname AS batter_name, p.usename || ' ' || p.lastname AS pitcher_name, x.*
FROM retro.plays x
LEFT JOIN retro.people b ON b.id = x.batter
LEFT JOIN retro.people p ON p.id = x.pitcher;

CREATE OR REPLACE VIEW mlb.pitches_named AS
SELECT g.game_date, g.season, g.game_type, g.away_team, g.home_team, g.retro_gid,
       b.name AS batter_name, p.name AS pitcher_name, x.*,
       a.event AS pa_event, a.description AS pa_description
FROM mlb.pitches x
JOIN mlb.games g USING (game_pk)
JOIN mlb.plate_appearances a USING (game_pk, at_bat_index)
LEFT JOIN mlb.players b ON b.mlb_id = x.batter_id
LEFT JOIN mlb.players p ON p.mlb_id = x.pitcher_id;
