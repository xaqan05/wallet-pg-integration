-- =====================================================================
-- Analitik SQL sorğuları
-- Hər sorğu "-- name:" sətri ilə başlayır; src/analysis.py onları
-- bu adlarla oxuyur və nəticələri results/sql/ qovluğuna yazır.
-- =====================================================================

-- name: q1_monthly_turnover
-- Aylıq xərc dövriyyəsi (AZN: ödəniş + məxaric + çıxan köçürmə), əməliyyat sayı və uğur faizi
SELECT date_trunc('month', t.created_at)::date                          AS month,
       COUNT(*)                                                         AS txn_count,
       COUNT(*) FILTER (WHERE t.status = 'success')                     AS success_count,
       ROUND(100.0 * COUNT(*) FILTER (WHERE t.status = 'success') / COUNT(*), 2)
                                                                        AS success_rate_pct,
       ROUND(SUM(t.amount) FILTER (WHERE t.status = 'success'
                                     AND t.txn_type <> 'deposit'), 2)   AS turnover_azn
FROM transactions t
JOIN wallets w ON w.wallet_id = t.wallet_id
WHERE w.currency = 'AZN'
  AND t.txn_type <> 'transfer_in'          -- köçürməni iki dəfə saymamaq üçün
GROUP BY 1
ORDER BY 1;

-- name: q2_top_spenders
-- Ödənişlərə ən çox xərcləyən 10 istifadəçi (JOIN + GROUP BY + HAVING)
SELECT u.user_id,
       u.full_name,
       u.city,
       COUNT(*)                  AS payment_count,
       ROUND(SUM(t.amount), 2)   AS total_spent_azn,
       ROUND(AVG(t.amount), 2)   AS avg_payment_azn
FROM users u
JOIN wallets w      ON w.user_id   = u.user_id
JOIN transactions t ON t.wallet_id = w.wallet_id
WHERE w.currency = 'AZN'
  AND t.txn_type = 'payment'
  AND t.status   = 'success'
GROUP BY u.user_id, u.full_name, u.city
HAVING COUNT(*) >= 5
ORDER BY total_spent_azn DESC
LIMIT 10;

-- name: q3_failure_by_type
-- Əməliyyat növü üzrə uğursuzluq faizi və səbəbləri
SELECT txn_type,
       COUNT(*)                                                           AS total,
       COUNT(*) FILTER (WHERE status = 'failed')                          AS failed,
       ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'failed') / COUNT(*), 2) AS failed_pct,
       COUNT(*) FILTER (WHERE failure_reason = 'insufficient_funds')      AS insufficient_funds,
       COUNT(*) FILTER (WHERE failure_reason = 'technical_error')         AS technical_error,
       COUNT(*) FILTER (WHERE status = 'pending')                         AS pending
FROM transactions
GROUP BY txn_type
ORDER BY failed_pct DESC;

-- name: q4_city_balances
-- Şəhərlər üzrə AZN balansları (CTE + PERCENTILE_CONT + HAVING)
WITH user_balance AS (
    SELECT u.user_id, u.city, SUM(w.balance) AS balance
    FROM users u
    JOIN wallets w ON w.user_id = u.user_id
    WHERE w.currency = 'AZN'
    GROUP BY u.user_id, u.city
)
SELECT city,
       COUNT(*)                                                             AS users,
       ROUND(AVG(balance), 2)                                               AS avg_balance,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY balance)::numeric, 2) AS median_balance,
       ROUND(SUM(balance), 2)                                               AS total_balance
FROM user_balance
GROUP BY city
HAVING COUNT(*) >= 30
ORDER BY total_balance DESC;

-- name: q5_monthly_growth
-- Aylıq dövriyyənin artımı: kumulyativ cəm və əvvəlki aya nisbətən dəyişmə (Window Functions)
WITH monthly AS (
    SELECT date_trunc('month', t.created_at)::date AS month,
           SUM(t.amount)                           AS turnover
    FROM transactions t
    JOIN wallets w ON w.wallet_id = t.wallet_id
    WHERE w.currency = 'AZN'
      AND t.status   = 'success'
      AND t.txn_type IN ('payment', 'withdrawal', 'transfer_out')
    GROUP BY 1
)
SELECT month,
       ROUND(turnover, 2)                                        AS turnover_azn,
       ROUND(SUM(turnover) OVER (ORDER BY month), 2)             AS cumulative_azn,
       ROUND(100.0 * (turnover - LAG(turnover) OVER (ORDER BY month))
             / LAG(turnover) OVER (ORDER BY month), 2)           AS mom_growth_pct
FROM monthly
ORDER BY month;

-- name: q6_merchant_categories
-- Ödəniş kateqoriyaları üzrə xərclər və reytinq (RANK)
SELECT merchant_category,
       COUNT(*)                                   AS payments,
       ROUND(SUM(t.amount), 2)                    AS total_azn,
       ROUND(AVG(t.amount), 2)                    AS avg_azn,
       RANK() OVER (ORDER BY SUM(t.amount) DESC)  AS rank_by_total
FROM transactions t
JOIN wallets w ON w.wallet_id = t.wallet_id
WHERE t.txn_type = 'payment'
  AND t.status   = 'success'
  AND w.currency = 'AZN'
GROUP BY merchant_category
ORDER BY rank_by_total;

-- name: q7_balance_consistency
-- Məlumat keyfiyyəti: pul kisəsinin balansı uğurlu əməliyyatların cəminə bərabərdirmi?
WITH movements AS (
    SELECT wallet_id,
           SUM(CASE WHEN txn_type IN ('deposit', 'transfer_in') THEN amount ELSE -amount END) AS computed
    FROM transactions
    WHERE status = 'success'
    GROUP BY wallet_id
)
SELECT COUNT(*)                                                        AS wallets_checked,
       COUNT(*) FILTER (WHERE w.balance <> COALESCE(m.computed, 0))    AS mismatches,
       ROUND(SUM(w.balance), 2)                                        AS total_balance_all_currencies
FROM wallets w
LEFT JOIN movements m USING (wallet_id);
