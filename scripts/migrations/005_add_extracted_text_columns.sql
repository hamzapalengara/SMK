-- Add columns for local attachment tracking and PDF text extraction

ALTER TABLE corporate_announcements_raw
ADD COLUMN local_attachment_path VARCHAR(1000) DEFAULT NULL AFTER attachment_url,
ADD COLUMN is_text_extracted TINYINT(1) NOT NULL DEFAULT 0 AFTER body,
ADD COLUMN extracted_text LONGTEXT DEFAULT NULL AFTER is_text_extracted;
