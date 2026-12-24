-- Keys a cloud makes itself: on AWS a new key also has a new id, the account's user name.
ALTER TABLE access.rotation_jobs ADD COLUMN IF NOT EXISTS new_username VARCHAR(255);
