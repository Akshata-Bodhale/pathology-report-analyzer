-- ============================================================================
-- schema.sql  (FULL schema, version 2 - includes the admin feature)
-- ----------------------------------------------------------------------------
-- USE THIS FILE FOR A BRAND NEW DATABASE.
--   * Already have the old database with data?  Do NOT run this file.
--     Run migration_admin.sql instead (it upgrades your existing tables
--     in place and keeps all users/reports).
--
-- HOW TO USE: open MySQL Workbench -> new SQL tab -> paste -> run all.
--
-- WHAT'S NEW compared with version 1 (good viva material):
--   users.role          'user' or 'admin'  -> role-based access control (RBAC)
--   users.is_active     lets an admin disable an account without deleting it
--   users.last_login    used by the "active users" KPI and report 1
--   reports.markers_found / flagged_count
--                       pre-computed counts so the dashboard doesn't have to
--                       COUNT() the big report_markers table every time
--   activity_logs       audit trail: who did what, when (login, upload, AI...)
-- ============================================================================

-- DROP DATABASE IF EXISTS pathology_db;  -- uncomment to reset everything

CREATE DATABASE IF NOT EXISTS pathology_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE pathology_db;

-- ----------------------------------------------------------------------------
-- users
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       INT AUTO_INCREMENT PRIMARY KEY,
    full_name     VARCHAR(150)  NOT NULL,
    email         VARCHAR(150)  NOT NULL UNIQUE,
    password_hash VARCHAR(255)  NOT NULL,
    role          ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    is_active     TINYINT(1)    NOT NULL DEFAULT 1,
    last_login    TIMESTAMP     NULL DEFAULT NULL,
    gender             ENUM('male', 'female', 'other') NULL DEFAULT NULL,
    date_of_birth      DATE NULL DEFAULT NULL,
    reminder_days      INT NOT NULL DEFAULT 90,
    last_reminder_sent TIMESTAMP NULL DEFAULT NULL,
    created_at    TIMESTAMP     DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- reports
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reports (
    report_id     INT AUTO_INCREMENT PRIMARY KEY,
    user_id       INT NOT NULL,
    file_name     VARCHAR(255) NOT NULL,
    raw_text      LONGTEXT,
    markers_found INT NOT NULL DEFAULT 0,
    flagged_count INT NOT NULL DEFAULT 0,
    uploaded_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_reports_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- report_markers
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS report_markers (
    marker_id   INT AUTO_INCREMENT PRIMARY KEY,
    report_id   INT NOT NULL,
    marker_name VARCHAR(100) NOT NULL,
    value       DECIMAL(12, 3) NOT NULL,
    unit        VARCHAR(30),
    normal_low  DECIMAL(12, 3) NOT NULL,
    normal_high DECIMAL(12, 3) NOT NULL,
    status      ENUM('Normal', 'Low', 'High') NOT NULL,
    severity    ENUM('Normal', 'Mild', 'Significant') NOT NULL DEFAULT 'Normal',
    CONSTRAINT fk_markers_report
        FOREIGN KEY (report_id) REFERENCES reports(report_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- ai_summaries
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_summaries (
    summary_id   INT AUTO_INCREMENT PRIMARY KEY,
    report_id    INT NOT NULL,
    summary_text LONGTEXT,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_summaries_report
        FOREIGN KEY (report_id) REFERENCES reports(report_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- activity_logs  (NEW)
-- ----------------------------------------------------------------------------
-- One row per notable event. user_id is NULLABLE and uses ON DELETE SET NULL
-- (not CASCADE) on purpose: if an admin deletes a user, we still want the
-- audit trail to survive -- the log row just loses its user link.
--
-- action values used by the app:
--   register, login, logout, upload, ai_summary, ai_error, chat,
--   admin_activate_user, admin_deactivate_user, admin_set_role,
--   admin_delete_user, admin_delete_report
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_logs (
    log_id     INT AUTO_INCREMENT PRIMARY KEY,
    user_id    INT NULL,
    action     VARCHAR(50)  NOT NULL,
    details    VARCHAR(500) NULL,
    created_at TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_logs_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE SET NULL
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- Indexes for the most common queries
-- ----------------------------------------------------------------------------
CREATE INDEX idx_reports_user_id     ON reports(user_id);
CREATE INDEX idx_reports_uploaded_at ON reports(uploaded_at);
CREATE INDEX idx_markers_report_id   ON report_markers(report_id);
CREATE INDEX idx_markers_name        ON report_markers(marker_name);
CREATE INDEX idx_summaries_report_id ON ai_summaries(report_id);
CREATE INDEX idx_logs_action_created ON activity_logs(action, created_at);
CREATE INDEX idx_logs_user_id        ON activity_logs(user_id);
