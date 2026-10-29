--
-- PostgreSQL database dump
--

\restrict wdGCoQter1V34hGSnXtwcEdPLVWPOixtqBnPE8xxO2Yv8KGDkZgAMy22ht5tgZL

-- Dumped from database version 16.15 (Homebrew)
-- Dumped by pg_dump version 16.15 (Homebrew)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: btree_gist; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;


--
-- Name: EXTENSION btree_gist; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION btree_gist IS 'support for indexing common datatypes in GiST';


--
-- Name: capture_rental_server_snapshot(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.capture_rental_server_snapshot() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE s record;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.server_snapshot IS DISTINCT FROM OLD.server_snapshot OR NEW.server_id<>OLD.server_id THEN
   RAISE EXCEPTION 'rental server snapshot is immutable' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT n.*,c.name AS category_name INTO s FROM server_node n JOIN category c ON c.id=n.category_id WHERE n.id=NEW.server_id FOR UPDATE OF n;
  IF NOT FOUND OR s.deleted_at IS NOT NULL THEN RAISE EXCEPTION 'deactivated server cannot accept rental' USING ERRCODE='23514'; END IF;
  NEW.server_snapshot=jsonb_build_object('id',s.id,'categoryId',s.category_id,'categoryName',s.category_name,
    'displayName',s.display_name,'nodeName',s.node_name,'cpuModel',s.cpu_model,'memoryGb',s.memory_gb,
    'gpuModel',s.gpu_model,'capturedAt',now(),'origin','RESERVATION');
 END IF;
 RETURN NEW;
END $$;


--
-- Name: guard_lease_release(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.guard_lease_release() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF OLD.released_at IS NULL AND NEW.released_at IS NOT NULL AND NEW.rental_id IS NOT NULL THEN
  IF NOT EXISTS(SELECT 1 FROM rental WHERE id=NEW.rental_id AND status='RETURNED') THEN
   RAISE EXCEPTION 'resource lease cannot be released before verified return' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;


--
-- Name: guard_returned(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.guard_returned() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF NEW.status='RETURNED' AND OLD.status<>'RETURNED' THEN
  IF OLD.status<>'RETURNING' OR NOT EXISTS (
   SELECT 1 FROM return_verification v JOIN job j ON j.id=v.job_id
   WHERE v.rental_id=NEW.id AND j.rental_id=NEW.id AND j.type='RETURN'
    AND j.desired_revision=NEW.desired_revision AND j.status='SUCCEEDED'
    AND v.result='PASS' AND v.attempt=j.retry_count
    AND (SELECT count(*) FROM verification_item i WHERE i.verification_id=v.id)=5
    AND NOT EXISTS (SELECT 1 FROM verification_item i WHERE i.verification_id=v.id AND i.passed IS DISTINCT FROM true)
  ) THEN RAISE EXCEPTION 'RETURNED requires complete current return verification' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;


--
-- Name: guard_server_deactivation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.guard_server_deactivation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
  IF EXISTS(SELECT 1 FROM rental WHERE server_id=NEW.id AND status NOT IN ('RETURNED','CANCELLED'))
    OR EXISTS(SELECT 1 FROM job WHERE server_id=NEW.id AND status='RUNNING')
    OR EXISTS(SELECT 1 FROM vmid_allocation WHERE server_id=NEW.id AND kind='RENTAL' AND released_at IS NULL)
    OR EXISTS(SELECT 1 FROM ip_lease WHERE server_id=NEW.id AND released_at IS NULL)
    OR EXISTS(SELECT 1 FROM gpu_lease WHERE server_id=NEW.id AND (owner_rental_id IS NOT NULL OR state<>'FREE'))
    OR EXISTS(SELECT 1 FROM vm_instance WHERE server_id=NEW.id AND state<>'DELETED') THEN
   RAISE EXCEPTION 'server still owns rental or uncertain resources' USING ERRCODE='23514';
  END IF;
 END IF;
 IF OLD.deleted_at IS NOT NULL AND (NEW.deleted_at IS DISTINCT FROM OLD.deleted_at OR NEW.deleted_by IS DISTINCT FROM OLD.deleted_by OR NEW.deleted_reason IS DISTINCT FROM OLD.deleted_reason) THEN
  RAISE EXCEPTION 'server deactivation is permanent' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;


--
-- Name: guard_template_allocation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.guard_template_allocation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM vmid_allocation WHERE id=NEW.vmid_allocation_id AND kind='TEMPLATE' AND released_at IS NULL) THEN
  RAISE EXCEPTION 'template requires held template allocation' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;


--
-- Name: immutable_allocation_identity(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.immutable_allocation_identity() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF ROW(NEW.vmid,NEW.server_id,NEW.rental_id,NEW.kind) IS DISTINCT FROM ROW(OLD.vmid,OLD.server_id,OLD.rental_id,OLD.kind) THEN
  RAISE EXCEPTION 'allocation identity cannot change' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounts (
    account_id bigint NOT NULL,
    login_id text NOT NULL,
    name text NOT NULL,
    password_hash text NOT NULL,
    status text DEFAULT 'NORMAL'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT accounts_login_id_check CHECK (((length(login_id) >= 1) AND (length(login_id) <= 254))),
    CONSTRAINT accounts_status_check CHECK ((status = ANY (ARRAY['NORMAL'::text, 'SUSPENDED'::text, 'TEMP_DELETED'::text, 'PERMANENT_DELETED'::text])))
);


--
-- Name: accounts_account_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.accounts ALTER COLUMN account_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.accounts_account_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_login_throttle; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_login_throttle (
    login_id text NOT NULL,
    failures integer DEFAULT 0 NOT NULL,
    window_start timestamp with time zone NOT NULL,
    blocked_until timestamp with time zone,
    CONSTRAINT auth_login_throttle_failures_check CHECK ((failures >= 0))
);


--
-- Name: auth_session; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_session (
    session_id uuid NOT NULL,
    account_id bigint NOT NULL,
    refresh_hash text NOT NULL,
    refresh_kind text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT auth_session_refresh_kind_check CHECK ((refresh_kind = ANY (ARRAY['refreshToken'::text, 'largeRefreshToken'::text])))
);


--
-- Name: board_users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.board_users (
    board_user_id bigint NOT NULL,
    account_id bigint NOT NULL,
    member_id bigint NOT NULL,
    nickname text NOT NULL
);


--
-- Name: board_users_board_user_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.board_users ALTER COLUMN board_user_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.board_users_board_user_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: category; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.category (
    id bigint NOT NULL,
    name text NOT NULL,
    description text,
    version bigint DEFAULT 0 NOT NULL,
    CONSTRAINT category_name_check CHECK (((length(TRIM(BOTH FROM name)) >= 1) AND (length(TRIM(BOTH FROM name)) <= 100))),
    CONSTRAINT category_version_check CHECK ((version >= 0))
);


--
-- Name: category_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.category ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.category_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: external_subject_binding; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.external_subject_binding (
    member_id bigint NOT NULL,
    issuer text NOT NULL,
    subject text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_checked_at timestamp with time zone,
    last_eligibility boolean
);


--
-- Name: external_member_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.external_member_id_seq
    START WITH 10000
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: external_member_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.external_member_id_seq OWNED BY public.external_subject_binding.member_id;


--
-- Name: flyway_schema_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.flyway_schema_history (
    installed_rank integer NOT NULL,
    version character varying(50),
    description character varying(200) NOT NULL,
    type character varying(20) NOT NULL,
    script character varying(1000) NOT NULL,
    checksum integer,
    installed_by character varying(100) NOT NULL,
    installed_on timestamp without time zone DEFAULT now() NOT NULL,
    execution_time integer NOT NULL,
    success boolean NOT NULL
);


--
-- Name: gpu_lease; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gpu_lease (
    server_id bigint NOT NULL,
    owner_rental_id bigint,
    owner_vmid integer,
    generation bigint DEFAULT 0 NOT NULL,
    state text DEFAULT 'FREE'::text NOT NULL,
    changed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT gpu_lease_check CHECK (((owner_rental_id IS NULL) = (owner_vmid IS NULL))),
    CONSTRAINT gpu_lease_check1 CHECK (((state <> 'FREE'::text) OR (owner_rental_id IS NULL))),
    CONSTRAINT gpu_lease_generation_check CHECK ((generation >= 0)),
    CONSTRAINT gpu_lease_state_check CHECK ((state = ANY (ARRAY['FREE'::text, 'HELD'::text, 'UNKNOWN'::text])))
);


--
-- Name: idempotency_record; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.idempotency_record (
    id bigint NOT NULL,
    member_id bigint NOT NULL,
    route text NOT NULL,
    idem_key text NOT NULL,
    payload_hash text NOT NULL,
    response_status integer,
    response_body jsonb,
    expires_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT idempotency_record_check CHECK (((response_status IS NULL) = (response_body IS NULL))),
    CONSTRAINT idempotency_record_idem_key_check CHECK (((length(idem_key) >= 1) AND (length(idem_key) <= 128))),
    CONSTRAINT idempotency_record_response_status_check CHECK (((response_status >= 100) AND (response_status <= 599)))
);


--
-- Name: idempotency_record_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.idempotency_record ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.idempotency_record_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: ip_lease; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ip_lease (
    id bigint NOT NULL,
    server_id bigint NOT NULL,
    rental_id bigint NOT NULL,
    address inet NOT NULL,
    allocated_at timestamp with time zone DEFAULT now() NOT NULL,
    released_at timestamp with time zone,
    CONSTRAINT ip_lease_check CHECK (((released_at IS NULL) OR (released_at >= allocated_at)))
);


--
-- Name: ip_lease_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.ip_lease ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.ip_lease_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: job; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.job (
    id bigint NOT NULL,
    server_id bigint NOT NULL,
    rental_id bigint NOT NULL,
    slot_id bigint,
    intent_key text NOT NULL,
    type text NOT NULL,
    step text DEFAULT 'QUEUED'::text NOT NULL,
    status text DEFAULT 'PENDING'::text NOT NULL,
    desired_revision bigint NOT NULL,
    priority integer DEFAULT 0 NOT NULL,
    worker_id text,
    locked_until timestamp with time zone,
    operation_id text,
    upid text,
    retry_count integer DEFAULT 0 NOT NULL,
    next_run_at timestamp with time zone NOT NULL,
    reason_code text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    result_payload_hash text,
    result_response jsonb,
    credential_step_hash text,
    CONSTRAINT job_check CHECK (((status = 'RUNNING'::text) = ((worker_id IS NOT NULL) AND (locked_until IS NOT NULL)))),
    CONSTRAINT job_desired_revision_check CHECK ((desired_revision >= 0)),
    CONSTRAINT job_retry_count_check CHECK ((retry_count >= 0)),
    CONSTRAINT job_status_check CHECK ((status = ANY (ARRAY['PENDING'::text, 'RUNNING'::text, 'SUCCEEDED'::text, 'FAILED'::text, 'CANCELLED'::text, 'SUPERSEDED'::text]))),
    CONSTRAINT job_type_check CHECK ((type = ANY (ARRAY['PREPARE'::text, 'RETURN'::text, 'RESET_CREDENTIAL'::text, 'START'::text, 'STOP'::text, 'SWITCH'::text])))
);


--
-- Name: job_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.job ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.job_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: metric_window; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.metric_window (
    window_start timestamp with time zone NOT NULL,
    metric text NOT NULL,
    value numeric NOT NULL,
    sample_count integer NOT NULL,
    CONSTRAINT metric_window_sample_count_check CHECK ((sample_count >= 0))
);


--
-- Name: notification_outbox; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_outbox (
    id bigint NOT NULL,
    member_id bigint NOT NULL,
    event_key text NOT NULL,
    channel text NOT NULL,
    payload jsonb NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    next_run_at timestamp with time zone NOT NULL,
    delivered_at timestamp with time zone,
    read_at timestamp with time zone,
    CONSTRAINT notification_outbox_attempts_check CHECK ((attempts >= 0)),
    CONSTRAINT notification_outbox_channel_check CHECK ((channel = 'IN_APP'::text))
);


--
-- Name: notification_outbox_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.notification_outbox ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.notification_outbox_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: rental; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rental (
    id bigint NOT NULL,
    member_id bigint NOT NULL,
    server_id bigint NOT NULL,
    status text DEFAULT 'RESERVED'::text NOT NULL,
    retained_reason text,
    contract_start timestamp with time zone NOT NULL,
    contract_end timestamp with time zone NOT NULL,
    purpose text NOT NULL,
    desired_revision bigint DEFAULT 0 NOT NULL,
    reason_code text,
    version bigint DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    server_snapshot jsonb NOT NULL,
    CONSTRAINT rental_check CHECK ((contract_start < contract_end)),
    CONSTRAINT rental_check1 CHECK (((status = 'RETAINED'::text) = (retained_reason IS NOT NULL))),
    CONSTRAINT rental_desired_revision_check CHECK ((desired_revision >= 0)),
    CONSTRAINT rental_purpose_check CHECK (((length(TRIM(BOTH FROM purpose)) >= 1) AND (length(TRIM(BOTH FROM purpose)) <= 2000))),
    CONSTRAINT rental_retained_reason_check CHECK (((retained_reason IS NULL) OR (retained_reason = 'BETWEEN_SLOTS'::text))),
    CONSTRAINT rental_snapshot_object CHECK ((jsonb_typeof(server_snapshot) = 'object'::text)),
    CONSTRAINT rental_status_check CHECK ((status = ANY (ARRAY['RESERVED'::text, 'PROVISIONING'::text, 'READY'::text, 'ACTIVE'::text, 'RETAINED'::text, 'RETURNING'::text, 'RETURNED'::text, 'CANCELLED'::text]))),
    CONSTRAINT rental_version_check CHECK ((version >= 0))
);


--
-- Name: rental_event; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rental_event (
    id bigint NOT NULL,
    rental_id bigint NOT NULL,
    job_id bigint,
    operation_id text,
    upid text,
    actor_id bigint,
    source text NOT NULL,
    request_id text NOT NULL,
    before_status text,
    after_status text,
    step text,
    reason_code text,
    reason_text text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: rental_event_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rental_event ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.rental_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: rental_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rental ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.rental_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: rental_slot; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rental_slot (
    id bigint NOT NULL,
    rental_id bigint NOT NULL,
    server_id bigint NOT NULL,
    start_at timestamp with time zone NOT NULL,
    end_at timestamp with time zone NOT NULL,
    blocked_start timestamp with time zone NOT NULL,
    blocked_end timestamp with time zone NOT NULL,
    state text DEFAULT 'SCHEDULED'::text NOT NULL,
    CONSTRAINT rental_slot_check CHECK ((start_at < end_at)),
    CONSTRAINT rental_slot_check1 CHECK (((blocked_start <= start_at) AND (end_at <= blocked_end))),
    CONSTRAINT rental_slot_state_check CHECK ((state = ANY (ARRAY['SCHEDULED'::text, 'ACTIVE'::text, 'COMPLETED'::text, 'CANCELLED'::text])))
);


--
-- Name: rental_slot_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rental_slot ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.rental_slot_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: resource_manifest; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.resource_manifest (
    rental_id bigint NOT NULL,
    server_id bigint NOT NULL,
    vmid integer NOT NULL,
    volume_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    snippet_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_by_command_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    ingress_rule_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    CONSTRAINT resource_manifest_created_by_command_ids_check CHECK ((jsonb_typeof(created_by_command_ids) = 'array'::text)),
    CONSTRAINT resource_manifest_ingress_rule_ids_check CHECK ((jsonb_typeof(ingress_rule_ids) = 'array'::text)),
    CONSTRAINT resource_manifest_snippet_ids_check CHECK ((jsonb_typeof(snippet_ids) = 'array'::text)),
    CONSTRAINT resource_manifest_volume_ids_check CHECK ((jsonb_typeof(volume_ids) = 'array'::text))
);


--
-- Name: return_verification; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.return_verification (
    id bigint NOT NULL,
    rental_id bigint NOT NULL,
    job_id bigint NOT NULL,
    result text NOT NULL,
    verified_at timestamp with time zone NOT NULL,
    attempt integer DEFAULT 0 NOT NULL,
    CONSTRAINT return_verification_attempt_check CHECK ((attempt >= 0)),
    CONSTRAINT return_verification_result_check CHECK ((result = ANY (ARRAY['PASS'::text, 'FAIL'::text, 'UNKNOWN'::text])))
);


--
-- Name: return_verification_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.return_verification ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.return_verification_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: role_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.role_accounts (
    account_id bigint NOT NULL,
    role_id bigint NOT NULL
);


--
-- Name: roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.roles (
    role_id bigint NOT NULL,
    name text NOT NULL,
    description text NOT NULL,
    CONSTRAINT roles_name_check CHECK ((name ~ '^ROLE_[A-Z_]+$'::text))
);


--
-- Name: roles_role_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.roles ALTER COLUMN role_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.roles_role_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: server_metadata_event; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.server_metadata_event (
    id bigint NOT NULL,
    server_id bigint NOT NULL,
    actor_id bigint NOT NULL,
    request_id text NOT NULL,
    action text NOT NULL,
    reason text NOT NULL,
    before_data jsonb NOT NULL,
    after_data jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL,
    CONSTRAINT server_metadata_event_action_check CHECK ((action = ANY (ARRAY['METADATA_UPDATED'::text, 'DEACTIVATED'::text]))),
    CONSTRAINT server_metadata_event_reason_check CHECK (((length(TRIM(BOTH FROM reason)) >= 1) AND (length(TRIM(BOTH FROM reason)) <= 500)))
);


--
-- Name: server_metadata_event_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.server_metadata_event ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.server_metadata_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: server_node; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.server_node (
    id bigint NOT NULL,
    category_id bigint NOT NULL,
    display_name text NOT NULL,
    node_name text NOT NULL,
    cpu_model text NOT NULL,
    memory_gb integer NOT NULL,
    gpu_model text NOT NULL,
    agent_endpoint_ref text,
    secret_ref text,
    node_ingress_port integer,
    vm_subnet cidr,
    gpu_mapping_ref text,
    active_template_version_id bigint,
    status text DEFAULT 'UNKNOWN'::text NOT NULL,
    observed_at timestamp with time zone,
    inventory_source text DEFAULT 'MANUAL'::text NOT NULL,
    version bigint DEFAULT 0 NOT NULL,
    status_reason text,
    changed_by bigint,
    changed_at timestamp with time zone,
    public_ssh_host text,
    public_ssh_port integer,
    observed_status text DEFAULT 'UNKNOWN'::text NOT NULL,
    vmid_start integer,
    vmid_end integer,
    ip_pool_start inet,
    ip_pool_end inet,
    deleted_at timestamp with time zone,
    deleted_by bigint,
    deleted_reason text,
    CONSTRAINT ip_pool_bounds CHECK ((((ip_pool_start IS NULL) AND (ip_pool_end IS NULL)) OR ((ip_pool_start IS NOT NULL) AND (ip_pool_end IS NOT NULL) AND (vm_subnet IS NOT NULL) AND (family(ip_pool_start) = 4) AND (family(ip_pool_end) = 4) AND (family((vm_subnet)::inet) = 4) AND (masklen(ip_pool_start) = 32) AND (masklen(ip_pool_end) = 32) AND (ip_pool_start <<= (vm_subnet)::inet) AND (ip_pool_end <<= (vm_subnet)::inet) AND (ip_pool_start > (host((network((vm_subnet)::inet))::inet))::inet) AND (ip_pool_end < (host(broadcast((vm_subnet)::inet)))::inet) AND (ip_pool_end >= ip_pool_start) AND ((ip_pool_end - ip_pool_start) <= 4095)))),
    CONSTRAINT public_ssh_host_format CHECK (((public_ssh_host IS NULL) OR (public_ssh_host ~ '^[A-Za-z0-9.-]+$'::text))),
    CONSTRAINT server_deletion_metadata CHECK ((((deleted_at IS NULL) AND (deleted_by IS NULL) AND (deleted_reason IS NULL)) OR ((deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL) AND ((length(TRIM(BOTH FROM deleted_reason)) >= 1) AND (length(TRIM(BOTH FROM deleted_reason)) <= 500))))),
    CONSTRAINT server_node_inventory_source_check CHECK ((inventory_source = ANY (ARRAY['MANUAL'::text, 'AGENT'::text, 'DEMO'::text]))),
    CONSTRAINT server_node_memory_gb_check CHECK ((memory_gb > 0)),
    CONSTRAINT server_node_node_ingress_port_check CHECK (((node_ingress_port >= 1) AND (node_ingress_port <= 65535))),
    CONSTRAINT server_node_observed_status_check CHECK ((observed_status = ANY (ARRAY['AVAILABLE'::text, 'MAINTENANCE'::text, 'QUARANTINED'::text, 'UNKNOWN'::text]))),
    CONSTRAINT server_node_public_ssh_port_check CHECK (((public_ssh_port >= 1) AND (public_ssh_port <= 65535))),
    CONSTRAINT server_node_status_check CHECK ((status = ANY (ARRAY['AVAILABLE'::text, 'MAINTENANCE'::text, 'QUARANTINED'::text, 'UNKNOWN'::text]))),
    CONSTRAINT server_node_version_check CHECK ((version >= 0)),
    CONSTRAINT vmid_pool_bounds CHECK ((((vmid_start IS NULL) AND (vmid_end IS NULL)) OR ((vmid_start IS NOT NULL) AND (vmid_end IS NOT NULL) AND (vmid_start >= 100) AND (vmid_end <= 999999999) AND (vmid_end >= vmid_start) AND ((vmid_end - vmid_start) <= 100000))))
);


--
-- Name: server_node_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.server_node ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.server_node_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: template_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.template_version (
    id bigint NOT NULL,
    server_id bigint NOT NULL,
    template_vmid integer NOT NULL,
    vmid_allocation_id bigint NOT NULL,
    image_hash text NOT NULL,
    driver_version text NOT NULL,
    approved_at timestamp with time zone,
    deprecated_at timestamp with time zone,
    approved_by bigint,
    approval_reason text
);


--
-- Name: template_version_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.template_version ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.template_version_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: verification_item; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.verification_item (
    id bigint NOT NULL,
    verification_id bigint NOT NULL,
    kind text NOT NULL,
    passed boolean,
    evidence jsonb NOT NULL,
    checked_at timestamp with time zone NOT NULL,
    CONSTRAINT verification_item_kind_check CHECK ((kind = ANY (ARRAY['ACCESS_BLOCKED'::text, 'VM_ABSENT'::text, 'VOLUMES_ABSENT'::text, 'SNIPPETS_ABSENT'::text, 'INGRESS_ABSENT'::text])))
);


--
-- Name: verification_item_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.verification_item ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.verification_item_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vm_credential; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vm_credential (
    id bigint NOT NULL,
    rental_id bigint NOT NULL,
    username text NOT NULL,
    credential_version integer NOT NULL,
    secret_ref text NOT NULL,
    encrypted_secret text NOT NULL,
    status text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT vm_credential_credential_version_check CHECK ((credential_version > 0)),
    CONSTRAINT vm_credential_status_check CHECK ((status = ANY (ARRAY['PENDING'::text, 'ACTIVE'::text, 'RETIRED'::text, 'FAILED'::text])))
);


--
-- Name: vm_credential_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.vm_credential ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.vm_credential_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vm_instance; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vm_instance (
    id bigint NOT NULL,
    rental_id bigint NOT NULL,
    server_id bigint NOT NULL,
    vmid integer NOT NULL,
    vmid_allocation_id bigint NOT NULL,
    ip inet,
    state text DEFAULT 'UNKNOWN'::text NOT NULL,
    observed_at timestamp with time zone,
    host_key_fingerprint text,
    access_enabled boolean DEFAULT false NOT NULL,
    CONSTRAINT vm_instance_state_check CHECK ((state = ANY (ARRAY['UNKNOWN'::text, 'PROVISIONING'::text, 'STOPPED'::text, 'RUNNING'::text, 'DELETING'::text, 'DELETED'::text, 'FAILED'::text])))
);


--
-- Name: vm_instance_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.vm_instance ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.vm_instance_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vmid_allocation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vmid_allocation (
    id bigint NOT NULL,
    vmid integer NOT NULL,
    server_id bigint NOT NULL,
    rental_id bigint,
    kind text NOT NULL,
    allocated_at timestamp with time zone DEFAULT now() NOT NULL,
    released_at timestamp with time zone,
    CONSTRAINT vmid_allocation_check CHECK (((kind = 'RENTAL'::text) = (rental_id IS NOT NULL))),
    CONSTRAINT vmid_allocation_check1 CHECK (((released_at IS NULL) OR (released_at >= allocated_at))),
    CONSTRAINT vmid_allocation_kind_check CHECK ((kind = ANY (ARRAY['TEMPLATE'::text, 'RENTAL'::text]))),
    CONSTRAINT vmid_allocation_vmid_check CHECK ((vmid >= 100))
);


--
-- Name: vmid_allocation_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.vmid_allocation ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.vmid_allocation_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: external_subject_binding member_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_subject_binding ALTER COLUMN member_id SET DEFAULT nextval('public.external_member_id_seq'::regclass);


--
-- Name: accounts accounts_login_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounts
    ADD CONSTRAINT accounts_login_id_key UNIQUE (login_id);


--
-- Name: accounts accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounts
    ADD CONSTRAINT accounts_pkey PRIMARY KEY (account_id);


--
-- Name: vmid_allocation allocation_rental_vmid_unique; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT allocation_rental_vmid_unique UNIQUE (rental_id, server_id, vmid);


--
-- Name: auth_login_throttle auth_login_throttle_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_login_throttle
    ADD CONSTRAINT auth_login_throttle_pkey PRIMARY KEY (login_id);


--
-- Name: auth_session auth_session_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_session
    ADD CONSTRAINT auth_session_pkey PRIMARY KEY (session_id);


--
-- Name: auth_session auth_session_refresh_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_session
    ADD CONSTRAINT auth_session_refresh_hash_key UNIQUE (refresh_hash);


--
-- Name: board_users board_users_account_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_users
    ADD CONSTRAINT board_users_account_id_key UNIQUE (account_id);


--
-- Name: board_users board_users_member_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_users
    ADD CONSTRAINT board_users_member_id_key UNIQUE (member_id);


--
-- Name: board_users board_users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_users
    ADD CONSTRAINT board_users_pkey PRIMARY KEY (board_user_id);


--
-- Name: category category_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category
    ADD CONSTRAINT category_name_key UNIQUE (name);


--
-- Name: category category_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category
    ADD CONSTRAINT category_pkey PRIMARY KEY (id);


--
-- Name: external_subject_binding external_subject_binding_issuer_subject_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_subject_binding
    ADD CONSTRAINT external_subject_binding_issuer_subject_key UNIQUE (issuer, subject);


--
-- Name: external_subject_binding external_subject_binding_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_subject_binding
    ADD CONSTRAINT external_subject_binding_pkey PRIMARY KEY (member_id);


--
-- Name: flyway_schema_history flyway_schema_history_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.flyway_schema_history
    ADD CONSTRAINT flyway_schema_history_pk PRIMARY KEY (installed_rank);


--
-- Name: gpu_lease gpu_lease_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gpu_lease
    ADD CONSTRAINT gpu_lease_pkey PRIMARY KEY (server_id);


--
-- Name: idempotency_record idempotency_record_member_id_route_idem_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_record
    ADD CONSTRAINT idempotency_record_member_id_route_idem_key_key UNIQUE (member_id, route, idem_key);


--
-- Name: idempotency_record idempotency_record_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_record
    ADD CONSTRAINT idempotency_record_pkey PRIMARY KEY (id);


--
-- Name: ip_lease ip_lease_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ip_lease
    ADD CONSTRAINT ip_lease_pkey PRIMARY KEY (id);


--
-- Name: job job_intent_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.job
    ADD CONSTRAINT job_intent_key_key UNIQUE (intent_key);


--
-- Name: job job_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.job
    ADD CONSTRAINT job_pkey PRIMARY KEY (id);


--
-- Name: metric_window metric_window_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.metric_window
    ADD CONSTRAINT metric_window_pkey PRIMARY KEY (window_start, metric);


--
-- Name: notification_outbox notification_outbox_event_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_outbox
    ADD CONSTRAINT notification_outbox_event_key_key UNIQUE (event_key);


--
-- Name: notification_outbox notification_outbox_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_outbox
    ADD CONSTRAINT notification_outbox_pkey PRIMARY KEY (id);


--
-- Name: rental_event rental_event_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_event
    ADD CONSTRAINT rental_event_pkey PRIMARY KEY (id);


--
-- Name: rental rental_id_server_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental
    ADD CONSTRAINT rental_id_server_id_key UNIQUE (id, server_id);


--
-- Name: rental rental_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental
    ADD CONSTRAINT rental_pkey PRIMARY KEY (id);


--
-- Name: rental_slot rental_slot_id_rental_id_server_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_slot
    ADD CONSTRAINT rental_slot_id_rental_id_server_id_key UNIQUE (id, rental_id, server_id);


--
-- Name: rental_slot rental_slot_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_slot
    ADD CONSTRAINT rental_slot_pkey PRIMARY KEY (id);


--
-- Name: resource_manifest resource_manifest_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_manifest
    ADD CONSTRAINT resource_manifest_pkey PRIMARY KEY (rental_id);


--
-- Name: return_verification return_verification_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.return_verification
    ADD CONSTRAINT return_verification_pkey PRIMARY KEY (id);


--
-- Name: role_accounts role_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_accounts
    ADD CONSTRAINT role_accounts_pkey PRIMARY KEY (account_id, role_id);


--
-- Name: roles roles_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles
    ADD CONSTRAINT roles_name_key UNIQUE (name);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (role_id);


--
-- Name: server_metadata_event server_metadata_event_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_metadata_event
    ADD CONSTRAINT server_metadata_event_pkey PRIMARY KEY (id);


--
-- Name: server_node server_node_node_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_node
    ADD CONSTRAINT server_node_node_name_key UNIQUE (node_name);


--
-- Name: server_node server_node_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_node
    ADD CONSTRAINT server_node_pkey PRIMARY KEY (id);


--
-- Name: rental_slot slot_no_overlap; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_slot
    ADD CONSTRAINT slot_no_overlap EXCLUDE USING gist (server_id WITH =, tstzrange(blocked_start, blocked_end, '[)'::text) WITH &&) WHERE ((state <> 'CANCELLED'::text));


--
-- Name: template_version template_version_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_version
    ADD CONSTRAINT template_version_pkey PRIMARY KEY (id);


--
-- Name: template_version template_version_server_id_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_version
    ADD CONSTRAINT template_version_server_id_id_key UNIQUE (server_id, id);


--
-- Name: verification_item verification_item_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.verification_item
    ADD CONSTRAINT verification_item_pkey PRIMARY KEY (id);


--
-- Name: verification_item verification_item_verification_id_kind_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.verification_item
    ADD CONSTRAINT verification_item_verification_id_kind_key UNIQUE (verification_id, kind);


--
-- Name: return_verification verification_one_per_attempt; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.return_verification
    ADD CONSTRAINT verification_one_per_attempt UNIQUE (job_id, attempt);


--
-- Name: vm_credential vm_credential_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_credential
    ADD CONSTRAINT vm_credential_pkey PRIMARY KEY (id);


--
-- Name: vm_credential vm_credential_rental_id_credential_version_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_credential
    ADD CONSTRAINT vm_credential_rental_id_credential_version_key UNIQUE (rental_id, credential_version);


--
-- Name: vm_instance vm_instance_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_instance
    ADD CONSTRAINT vm_instance_pkey PRIMARY KEY (id);


--
-- Name: vm_instance vm_instance_rental_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_instance
    ADD CONSTRAINT vm_instance_rental_id_key UNIQUE (rental_id);


--
-- Name: vm_instance vm_instance_vmid_allocation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_instance
    ADD CONSTRAINT vm_instance_vmid_allocation_id_key UNIQUE (vmid_allocation_id);


--
-- Name: vmid_allocation vmid_allocation_id_rental_id_server_id_vmid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT vmid_allocation_id_rental_id_server_id_vmid_key UNIQUE (id, rental_id, server_id, vmid);


--
-- Name: vmid_allocation vmid_allocation_id_server_id_vmid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT vmid_allocation_id_server_id_vmid_key UNIQUE (id, server_id, vmid);


--
-- Name: vmid_allocation vmid_allocation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT vmid_allocation_pkey PRIMARY KEY (id);


--
-- Name: auth_session_account_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_session_account_idx ON public.auth_session USING btree (account_id);


--
-- Name: credential_active_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX credential_active_unique ON public.vm_credential USING btree (rental_id) WHERE (status = 'ACTIVE'::text);


--
-- Name: credential_pending_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX credential_pending_unique ON public.vm_credential USING btree (rental_id) WHERE (status = 'PENDING'::text);


--
-- Name: flyway_schema_history_s_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX flyway_schema_history_s_idx ON public.flyway_schema_history USING btree (success);


--
-- Name: idem_expiry_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idem_expiry_idx ON public.idempotency_record USING btree (expires_at);


--
-- Name: ip_active_per_node_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ip_active_per_node_unique ON public.ip_lease USING btree (server_id, address) WHERE (released_at IS NULL);


--
-- Name: ip_active_per_rental_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ip_active_per_rental_unique ON public.ip_lease USING btree (rental_id) WHERE (released_at IS NULL);


--
-- Name: job_due_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX job_due_idx ON public.job USING btree (next_run_at, priority DESC, id) WHERE (status = 'PENDING'::text);


--
-- Name: job_one_running_per_server; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX job_one_running_per_server ON public.job USING btree (server_id) WHERE (status = 'RUNNING'::text);


--
-- Name: job_rental_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX job_rental_idx ON public.job USING btree (rental_id, id);


--
-- Name: outbox_pending_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX outbox_pending_idx ON public.notification_outbox USING btree (next_run_at, id) WHERE (delivered_at IS NULL);


--
-- Name: rental_event_timeline_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rental_event_timeline_idx ON public.rental_event USING btree (rental_id, created_at, id);


--
-- Name: rental_lifecycle_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rental_lifecycle_idx ON public.rental USING btree (server_id, id) WHERE (status <> ALL (ARRAY['RETURNED'::text, 'CANCELLED'::text]));


--
-- Name: rental_member_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rental_member_created_idx ON public.rental USING btree (member_id, created_at DESC, id DESC);


--
-- Name: rental_server_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rental_server_idx ON public.rental USING btree (server_id);


--
-- Name: server_category_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX server_category_idx ON public.server_node USING btree (category_id);


--
-- Name: server_metadata_event_server_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX server_metadata_event_server_idx ON public.server_metadata_event USING btree (server_id, id DESC);


--
-- Name: slot_rental_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX slot_rental_idx ON public.rental_slot USING btree (rental_id, server_id);


--
-- Name: vmid_cluster_active_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX vmid_cluster_active_unique ON public.vmid_allocation USING btree (vmid) WHERE (released_at IS NULL);


--
-- Name: vmid_rental_active_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX vmid_rental_active_unique ON public.vmid_allocation USING btree (rental_id) WHERE ((released_at IS NULL) AND (rental_id IS NOT NULL));


--
-- Name: vmid_allocation allocation_identity_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER allocation_identity_guard BEFORE UPDATE ON public.vmid_allocation FOR EACH ROW EXECUTE FUNCTION public.immutable_allocation_identity();


--
-- Name: ip_lease ip_release_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER ip_release_guard BEFORE UPDATE ON public.ip_lease FOR EACH ROW EXECUTE FUNCTION public.guard_lease_release();


--
-- Name: rental rental_returned_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rental_returned_guard BEFORE UPDATE ON public.rental FOR EACH ROW EXECUTE FUNCTION public.guard_returned();


--
-- Name: rental rental_snapshot_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER rental_snapshot_guard BEFORE INSERT OR UPDATE OF server_snapshot, server_id ON public.rental FOR EACH ROW EXECUTE FUNCTION public.capture_rental_server_snapshot();


--
-- Name: server_node server_deactivation_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER server_deactivation_guard BEFORE UPDATE OF deleted_at, deleted_by, deleted_reason ON public.server_node FOR EACH ROW EXECUTE FUNCTION public.guard_server_deactivation();


--
-- Name: template_version template_allocation_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER template_allocation_guard BEFORE INSERT OR UPDATE ON public.template_version FOR EACH ROW EXECUTE FUNCTION public.guard_template_allocation();


--
-- Name: vmid_allocation vmid_release_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER vmid_release_guard BEFORE UPDATE ON public.vmid_allocation FOR EACH ROW EXECUTE FUNCTION public.guard_lease_release();


--
-- Name: server_node active_template_same_server; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_node
    ADD CONSTRAINT active_template_same_server FOREIGN KEY (id, active_template_version_id) REFERENCES public.template_version(server_id, id);


--
-- Name: auth_session auth_session_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_session
    ADD CONSTRAINT auth_session_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(account_id);


--
-- Name: board_users board_users_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_users
    ADD CONSTRAINT board_users_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(account_id);


--
-- Name: board_users board_users_member_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_users
    ADD CONSTRAINT board_users_member_id_fkey FOREIGN KEY (member_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: gpu_lease gpu_lease_owner_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gpu_lease
    ADD CONSTRAINT gpu_lease_owner_rental_id_server_id_fkey FOREIGN KEY (owner_rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: gpu_lease gpu_lease_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gpu_lease
    ADD CONSTRAINT gpu_lease_server_id_fkey FOREIGN KEY (server_id) REFERENCES public.server_node(id);


--
-- Name: idempotency_record idempotency_record_member_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_record
    ADD CONSTRAINT idempotency_record_member_id_fkey FOREIGN KEY (member_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: ip_lease ip_lease_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ip_lease
    ADD CONSTRAINT ip_lease_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: job job_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.job
    ADD CONSTRAINT job_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: job job_slot_id_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.job
    ADD CONSTRAINT job_slot_id_rental_id_server_id_fkey FOREIGN KEY (slot_id, rental_id, server_id) REFERENCES public.rental_slot(id, rental_id, server_id);


--
-- Name: resource_manifest manifest_owned_vmid; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_manifest
    ADD CONSTRAINT manifest_owned_vmid FOREIGN KEY (rental_id, server_id, vmid) REFERENCES public.vmid_allocation(rental_id, server_id, vmid);


--
-- Name: notification_outbox notification_outbox_member_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_outbox
    ADD CONSTRAINT notification_outbox_member_id_fkey FOREIGN KEY (member_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: rental_event rental_event_actor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_event
    ADD CONSTRAINT rental_event_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: rental_event rental_event_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_event
    ADD CONSTRAINT rental_event_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.job(id);


--
-- Name: rental_event rental_event_rental_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_event
    ADD CONSTRAINT rental_event_rental_id_fkey FOREIGN KEY (rental_id) REFERENCES public.rental(id);


--
-- Name: rental rental_member_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental
    ADD CONSTRAINT rental_member_id_fkey FOREIGN KEY (member_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: rental rental_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental
    ADD CONSTRAINT rental_server_id_fkey FOREIGN KEY (server_id) REFERENCES public.server_node(id);


--
-- Name: rental_slot rental_slot_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rental_slot
    ADD CONSTRAINT rental_slot_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: resource_manifest resource_manifest_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resource_manifest
    ADD CONSTRAINT resource_manifest_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: return_verification return_verification_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.return_verification
    ADD CONSTRAINT return_verification_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.job(id);


--
-- Name: return_verification return_verification_rental_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.return_verification
    ADD CONSTRAINT return_verification_rental_id_fkey FOREIGN KEY (rental_id) REFERENCES public.rental(id);


--
-- Name: role_accounts role_accounts_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_accounts
    ADD CONSTRAINT role_accounts_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(account_id) ON DELETE CASCADE;


--
-- Name: role_accounts role_accounts_role_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_accounts
    ADD CONSTRAINT role_accounts_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.roles(role_id);


--
-- Name: server_metadata_event server_metadata_event_actor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_metadata_event
    ADD CONSTRAINT server_metadata_event_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.external_subject_binding(member_id);


--
-- Name: server_metadata_event server_metadata_event_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_metadata_event
    ADD CONSTRAINT server_metadata_event_server_id_fkey FOREIGN KEY (server_id) REFERENCES public.server_node(id);


--
-- Name: server_node server_node_category_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.server_node
    ADD CONSTRAINT server_node_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.category(id);


--
-- Name: template_version template_version_approved_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_version
    ADD CONSTRAINT template_version_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES public.external_subject_binding(member_id);


--
-- Name: template_version template_version_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_version
    ADD CONSTRAINT template_version_server_id_fkey FOREIGN KEY (server_id) REFERENCES public.server_node(id);


--
-- Name: template_version template_version_vmid_allocation_id_server_id_template_vmi_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_version
    ADD CONSTRAINT template_version_vmid_allocation_id_server_id_template_vmi_fkey FOREIGN KEY (vmid_allocation_id, server_id, template_vmid) REFERENCES public.vmid_allocation(id, server_id, vmid);


--
-- Name: verification_item verification_item_verification_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.verification_item
    ADD CONSTRAINT verification_item_verification_id_fkey FOREIGN KEY (verification_id) REFERENCES public.return_verification(id);


--
-- Name: vm_credential vm_credential_rental_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_credential
    ADD CONSTRAINT vm_credential_rental_id_fkey FOREIGN KEY (rental_id) REFERENCES public.rental(id);


--
-- Name: vm_instance vm_instance_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_instance
    ADD CONSTRAINT vm_instance_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: vm_instance vm_instance_vmid_allocation_id_rental_id_server_id_vmid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vm_instance
    ADD CONSTRAINT vm_instance_vmid_allocation_id_rental_id_server_id_vmid_fkey FOREIGN KEY (vmid_allocation_id, rental_id, server_id, vmid) REFERENCES public.vmid_allocation(id, rental_id, server_id, vmid);


--
-- Name: vmid_allocation vmid_allocation_rental_id_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT vmid_allocation_rental_id_server_id_fkey FOREIGN KEY (rental_id, server_id) REFERENCES public.rental(id, server_id);


--
-- Name: vmid_allocation vmid_allocation_server_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vmid_allocation
    ADD CONSTRAINT vmid_allocation_server_id_fkey FOREIGN KEY (server_id) REFERENCES public.server_node(id);


--
-- PostgreSQL database dump complete
--

\unrestrict wdGCoQter1V34hGSnXtwcEdPLVWPOixtqBnPE8xxO2Yv8KGDkZgAMy22ht5tgZL

