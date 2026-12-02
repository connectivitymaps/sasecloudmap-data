import json
from pathlib import Path

WORKTREE_ROOT = Path(__file__).resolve().parent.parent


def _read_workflow(relative_path: str) -> str:
    return (WORKTREE_ROOT / relative_path).read_text(encoding="utf-8")


def _job_block(workflow_text: str, job_name: str) -> str:
    lines = workflow_text.splitlines()
    start = lines.index(f"  {job_name}:")
    end = len(lines)

    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.startswith("  ") and not line.startswith("    ") and line.endswith(":"):
            end = index
            break

    return "\n".join(lines[start:end])


def _step_block(job_block: str, step_name: str) -> str:
    lines = job_block.splitlines()
    start = lines.index(f'      - name: "{step_name}"')
    end = len(lines)

    for index in range(start + 1, len(lines)):
        if lines[index].startswith("      - name:"):
            end = index
            break

    return "\n".join(lines[start:end])


def test_build_provider_status_marks_snapshot_warning_as_ineligible():
    from provider_data.utils.workflow_status import build_provider_status

    status = build_provider_status(
        provider_name="forcepoint",
        script="forcepoint_geojson",
        output_file="forcepoint.json",
        refresh_outcome="success",
        output_exists=True,
        snapshot_outcome="failure",
        deploy_outcome="skipped",
    )

    assert status["eligible_for_snapshot"] is False
    assert status["reasons"] == ["snapshot_warning"]


def test_run_all_refresh_uses_single_worker():
    from provider_data.run_all import max_workers_for_run

    assert max_workers_for_run(refresh=True) == 1
    assert max_workers_for_run(refresh=False) == 3


def test_finalize_dev_update_uploads_carried_forward_snapshot_without_fresh_files(
    monkeypatch, tmp_path
):
    from provider_data.utils import finalize_dev_update

    artifacts_dir = tmp_path / "artifacts"
    status_dir = artifacts_dir / "provider-status-cloudflare"
    status_dir.mkdir(parents=True)
    (status_dir / "cloudflare.json").write_text(
        json.dumps(
            {
                "provider_name": "cloudflare",
                "script": "cloudflare_geojson",
                "output_file": "cloudflare.json",
                "refresh_outcome": "success",
                "output_exists": True,
                "snapshot_outcome": "failure",
                "deploy_outcome": "skipped",
                "eligible_for_snapshot": False,
                "reasons": ["snapshot_warning"],
            }
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "output"
    output_dir.mkdir()

    monkeypatch.setenv("R2_BUCKET_NAME", "test-bucket")
    monkeypatch.setattr(finalize_dev_update, "load_dotenv", lambda: None)
    monkeypatch.setattr(finalize_dev_update, "get_s3_client", lambda: object())
    monkeypatch.setattr(
        finalize_dev_update,
        "get_latest_snapshot_prefix",
        lambda client, bucket: "2026-04-09",
    )
    monkeypatch.setattr(
        finalize_dev_update,
        "download_snapshot",
        lambda client, bucket, prefix: {"cloudflare.json": {"features": ["old"]}},
    )

    captured = {}

    def fake_upload_snapshots(staging_dir, timestamp=None):
        captured["timestamp"] = timestamp
        captured["files"] = sorted(path.name for path in staging_dir.glob("*.json"))
        captured["payload"] = (staging_dir / "cloudflare.json").read_text(
            encoding="utf-8"
        )

    monkeypatch.setattr(finalize_dev_update, "upload_snapshots", fake_upload_snapshots)

    result = finalize_dev_update.finalize_dev_update(
        expected_records=[
            {
                "script": "cloudflare_geojson",
                "provider_name": "cloudflare",
                "output_file": "cloudflare.json",
            }
        ],
        artifacts_dir=artifacts_dir,
        output_dir=output_dir,
    )

    assert result["has_deployed"] is False
    assert result["staged_current"] == []
    assert result["carried_forward"] == ["cloudflare.json"]
    assert captured["files"] == ["cloudflare.json"]
    assert captured["payload"] == '{"features": ["old"]}'


def test_finalize_dev_update_cleans_up_temporary_staging_directory(
    monkeypatch, tmp_path
):
    from provider_data.utils import finalize_dev_update

    artifacts_dir = tmp_path / "artifacts"
    status_dir = artifacts_dir / "provider-status-cloudflare"
    status_dir.mkdir(parents=True)
    (status_dir / "cloudflare.json").write_text(
        json.dumps(
            {
                "provider_name": "cloudflare",
                "script": "cloudflare_geojson",
                "output_file": "cloudflare.json",
                "refresh_outcome": "success",
                "output_exists": True,
                "snapshot_outcome": "success",
                "deploy_outcome": "success",
                "eligible_for_snapshot": True,
                "reasons": [],
            }
        ),
        encoding="utf-8",
    )

    output_artifact_dir = artifacts_dir / "provider-output-cloudflare"
    output_artifact_dir.mkdir(parents=True)
    (output_artifact_dir / "cloudflare.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("R2_BUCKET_NAME", "test-bucket")
    monkeypatch.setattr(finalize_dev_update, "load_dotenv", lambda: None)
    monkeypatch.setattr(finalize_dev_update, "get_s3_client", lambda: object())
    monkeypatch.setattr(
        finalize_dev_update, "get_latest_snapshot_prefix", lambda client, bucket: None
    )

    staging_dirs = []
    monkeypatch.setattr(
        finalize_dev_update,
        "upload_snapshots",
        lambda staging_dir, timestamp=None: staging_dirs.append(staging_dir),
    )

    finalize_dev_update.finalize_dev_update(
        expected_records=[
            {
                "script": "cloudflare_geojson",
                "provider_name": "cloudflare",
                "output_file": "cloudflare.json",
            }
        ],
        artifacts_dir=artifacts_dir,
        output_dir=tmp_path / "output",
    )

    assert len(staging_dirs) == 1
    assert not staging_dirs[0].exists()


def test_dev_update_workflow_scopes_proxy_to_refresh_step():
    job_block = _job_block(
        _read_workflow(".github/workflows/update_dev_unified.yaml"),
        "update-providers",
    )
    refresh_step = _step_block(
        job_block, "Refresh ${{ matrix.provider.provider_name }}"
    )

    assert 'group: "shared-proxy-endpoint"' in job_block
    assert "max-parallel: 1" in job_block
    assert 'name: "Authorize runner IP for shared proxy endpoint"' in job_block
    assert 'name: "Export HTTPS proxy environment"' not in job_block
    assert (
        "uv run python -m provider_data.utils.update_proxy_endpoint"
        " --propagation-seconds 15" in job_block
    )
    assert (
        'echo "HTTPS_PROXY=https://${PROXY_ENDPOINT}:443" >> "$GITHUB_ENV"'
        not in job_block
    )
    assert "source .env" in refresh_step
    assert (
        'HTTPS_PROXY="https://${PROXY_ENDPOINT}:443" '
        "uv run provider_data/${{ matrix.provider.script }}.py --refresh"
        in refresh_step
    )

    authorize_index = job_block.index(
        'name: "Authorize runner IP for shared proxy endpoint"'
    )
    refresh_index = job_block.index(
        'name: "Refresh ${{ matrix.provider.provider_name }}"'
    )

    assert authorize_index < refresh_index


def test_main_update_workflow_does_not_enable_proxy():
    job_block = _job_block(
        _read_workflow(".github/workflows/update_main.yaml"),
        "update-providers",
    )

    assert 'group: "shared-proxy-endpoint"' not in job_block
    assert "max-parallel: 1" not in job_block
    assert 'name: "Authorize runner IP for shared proxy endpoint"' not in job_block
    assert 'name: "Export HTTPS proxy environment"' not in job_block
    assert "provider_data.utils.update_proxy_endpoint" not in job_block
    assert "HTTPS_PROXY=" not in job_block


def test_dev_workflow_reuses_akamai_geocoding_before_refresh():
    job = _job_block(
        _read_workflow(".github/workflows/update_dev_unified.yaml"), "update-providers"
    )
    cache = _step_block(job, "Restore Akamai geocoding")
    save = _step_block(job, "Save Akamai geocoding")

    assert "if: matrix.provider.provider_name == 'akamai'" in cache
    assert "path: .cache/akamai-geocoding" in cache
    assert "${{ github.run_id }}-${{ github.run_attempt }}" in cache
    assert "restore-keys:" in cache
    assert "uses: actions/cache/restore@v5" in cache
    assert "uses: actions/cache/save@v5" in save
    assert "always()" in save
    assert "matrix.provider.provider_name == 'akamai'" in save
    assert "hashFiles('.cache/akamai-geocoding/*.json') != ''" in save
    assert "path: .cache/akamai-geocoding" in save
    assert job.index('name: "Restore Akamai geocoding"') < job.index(
        'name: "Refresh ${{ matrix.provider.provider_name }}"'
    )
