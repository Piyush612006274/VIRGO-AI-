# Virgo shared activity pilot

The USER page in the source workspace is the owner dashboard. It uses a service-role key from `Backend/.env` and loads shared tester activity automatically at startup. No owner OTP is required. The service-role key is source-only and must never be added to `config.env`, an EXE, or a tester machine.

## Configure Supabase

1. Create a Supabase project and run `migrations/20261206_virgo_user_activity.sql` in its SQL Editor.
2. In the owner's source-only `Backend/.env`, set `VIRGO_SUPABASE_URL`, `VIRGO_SUPABASE_PUBLISHABLE_KEY`, and `VIRGO_SUPABASE_SECRET_KEY`. The legacy `VIRGO_SUPABASE_ANON_KEY` and `VIRGO_SUPABASE_SERVICE_ROLE_KEY` names are accepted for migration, but new projects should use publishable/secret keys. Keep the secret key private and out of all builds.
3. Configure Supabase Auth email OTP delivery. The distributed EXE needs only `VIRGO_SUPABASE_URL` and `VIRGO_SUPABASE_PUBLISHABLE_KEY` in `%LOCALAPPDATA%\VirgoAI\config.env` (this key is designed for desktop clients; RLS still protects data).
4. Tester opens the EXE, signs in using their own email OTP, and explicitly opts into sharing. Only then will completed prompt/answer pairs be uploaded. Audio and attachments are excluded. Offline entries are queued locally and retried.

## Owner review and SLM

The source dashboard lists users and their shared prompt/answer pairs. For each message, `Need to SLM` adds the pair to the owner's local approved dataset and records the decision remotely; `Don't need to SLM` rejects it. These labels do not change model weights immediately. Training still follows the local dataset/evaluation gates.

The secret key bypasses row-level security, so keep `Backend/.env` private and use it only on the owner's source machine. The EXE deliberately ignores `VIRGO_SUPABASE_SECRET_KEY` and the legacy service-role variable even if present in its environment. The free Supabase plan has finite quotas and may pause inactive projects; offline tester queues retry later. Users can turn sharing off; this clears unsent records but does not delete records already uploaded.
