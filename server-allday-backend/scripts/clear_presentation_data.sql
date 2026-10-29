-- Run only after a private backup and stopping the API. Real equipment is never selected.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
DO $$ BEGIN
 IF current_database() NOT IN ('capdi_demo','capdi_test') THEN RAISE EXCEPTION 'Unexpected database'; END IF;
END $$;
LOCK TABLE server_node,rental,job,accounts IN EXCLUSIVE MODE;
CREATE TEMP TABLE retained_accounts ON COMMIT DROP AS
 SELECT a.account_id,b.member_id,a.login_id FROM accounts a JOIN board_users b USING(account_id)
 WHERE a.login_id IN ('junseok@demo.local','student2@demo.local','admin@demo.local');
CREATE TEMP TABLE removed_servers ON COMMIT DROP AS SELECT id FROM server_node WHERE inventory_source='DEMO';
CREATE TEMP TABLE removed_rentals ON COMMIT DROP AS SELECT id FROM rental WHERE server_id IN (SELECT id FROM removed_servers);
CREATE TEMP TABLE removed_jobs ON COMMIT DROP AS SELECT id FROM job WHERE rental_id IN (SELECT id FROM removed_rentals);
CREATE TEMP TABLE removed_accounts ON COMMIT DROP AS SELECT a.account_id,b.member_id,a.login_id FROM accounts a JOIN board_users b USING(account_id) WHERE a.account_id NOT IN (SELECT account_id FROM retained_accounts);
DO $$ BEGIN
 IF (SELECT count(*) FROM retained_accounts)<>3 THEN RAISE EXCEPTION 'Expected two students and one administrator'; END IF;
 IF EXISTS(SELECT 1 FROM job WHERE server_id IN (SELECT id FROM removed_servers) AND status='RUNNING') THEN RAISE EXCEPTION 'A presentation worker is still running'; END IF;
 IF EXISTS(SELECT 1 FROM rental WHERE member_id IN (SELECT member_id FROM removed_accounts) AND id NOT IN (SELECT id FROM removed_rentals)) THEN RAISE EXCEPTION 'An account owns real rental history'; END IF;
 IF (SELECT count(*) FROM retained_accounts k JOIN role_accounts ra USING(account_id) JOIN roles r USING(role_id) WHERE r.name='ROLE_ADMIN')<>1 THEN RAISE EXCEPTION 'Unexpected administrator role membership'; END IF;
END $$;

DELETE FROM idempotency_record i WHERE i.member_id IN (SELECT member_id FROM removed_accounts)
 OR EXISTS(SELECT 1 FROM removed_rentals x WHERE i.route LIKE '%/rentals/'||x.id||'/%' OR (i.route='POST /api/v1/rentals' AND i.response_body->>'id'=x.id::text))
 OR EXISTS(SELECT 1 FROM removed_servers x WHERE i.route LIKE '%/servers/'||x.id||'/%' OR i.route='DELETE /api/v1/admin/servers/'||x.id OR i.route='POST /api/v1/admin/servers' AND i.response_body->>'id'=x.id::text)
 OR EXISTS(SELECT 1 FROM removed_jobs x WHERE i.route LIKE '%/jobs/'||x.id||'/%');
DELETE FROM notification_outbox n WHERE n.member_id IN (SELECT member_id FROM removed_accounts)
 OR n.payload->>'rentalId' IN (SELECT id::text FROM removed_rentals)
 OR EXISTS(SELECT 1 FROM removed_rentals x WHERE n.event_key LIKE 'rental:'||x.id||':%');
DELETE FROM verification_item WHERE verification_id IN (SELECT id FROM return_verification WHERE rental_id IN (SELECT id FROM removed_rentals));
DELETE FROM return_verification WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM rental_event WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM job WHERE id IN (SELECT id FROM removed_jobs);
DELETE FROM rental_slot WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM vm_credential WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM resource_manifest WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM vm_instance WHERE rental_id IN (SELECT id FROM removed_rentals);
DELETE FROM ip_lease WHERE server_id IN (SELECT id FROM removed_servers);
DELETE FROM gpu_lease WHERE server_id IN (SELECT id FROM removed_servers);
UPDATE server_node SET active_template_version_id=NULL WHERE id IN (SELECT id FROM removed_servers);
DELETE FROM template_version WHERE server_id IN (SELECT id FROM removed_servers);
DELETE FROM vmid_allocation WHERE server_id IN (SELECT id FROM removed_servers);
DELETE FROM rental WHERE id IN (SELECT id FROM removed_rentals);
DELETE FROM server_metadata_event WHERE server_id IN (SELECT id FROM removed_servers);
DELETE FROM server_node WHERE id IN (SELECT id FROM removed_servers);

DELETE FROM auth_session WHERE account_id IN (SELECT account_id FROM removed_accounts);
DELETE FROM auth_login_throttle WHERE login_id IN (SELECT login_id FROM removed_accounts);
DELETE FROM role_accounts WHERE account_id IN (SELECT account_id FROM removed_accounts);
DELETE FROM board_users WHERE account_id IN (SELECT account_id FROM removed_accounts);
DELETE FROM accounts WHERE account_id IN (SELECT account_id FROM removed_accounts);
DELETE FROM external_subject_binding WHERE member_id IN (SELECT member_id FROM removed_accounts);

CREATE TEMP TABLE removed_categories ON COMMIT DROP AS SELECT c.id FROM category c WHERE NOT EXISTS(SELECT 1 FROM server_node s WHERE s.category_id=c.id);
DELETE FROM idempotency_record i WHERE i.route='POST /api/v1/admin/categories' AND i.response_body->>'id' IN (SELECT id::text FROM removed_categories);
DELETE FROM category WHERE id IN (SELECT id FROM removed_categories);
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM server_node WHERE inventory_source='DEMO') THEN RAISE EXCEPTION 'Presentation inventory remains'; END IF;
 IF (SELECT count(*) FROM accounts)<>3 THEN RAISE EXCEPTION 'Unexpected account count'; END IF;
END $$;
COMMIT;
