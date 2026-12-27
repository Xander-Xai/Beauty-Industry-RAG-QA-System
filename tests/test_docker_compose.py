import os

import pytest
import yaml


def test_base_compose_has_infrastructure():
    """主编排文件应包含基础设施服务。"""
    with open("docker-compose.yml") as f:
        config = yaml.safe_load(f)
    services = config.get("services", {})
    assert "redis" in services
    assert "elasticsearch" in services
    assert "app" in services


def test_base_compose_persists_single_host_identity_and_audit_data():
    with open("docker-compose.yml") as f:
        config = yaml.safe_load(f)
    app = config["services"]["app"]
    assert "identity-data:/app/data" in app["volumes"]
    assert "audit-data:/audit" in app["volumes"]
    assert "identity-data" in config["volumes"]
    assert "audit-data" in config["volumes"]


def test_industrial_compose_requires_distinct_persistent_identity_and_audit_mounts():
    with open("docker-compose.industrial.yml") as f:
        config = yaml.safe_load(f)
    app = config["services"]["app"]
    assert any("RAG_IDENTITY_DATA_DIR" in mount and mount.endswith(":/app/data") for mount in app["volumes"])
    assert any("RAG_AUDIT_DATA_DIR" in mount and mount.endswith(":/audit") for mount in app["volumes"])
    assert "--workers" in app["command"]
    assert app["command"][app["command"].index("--workers") + 1] == "1"


def test_app_image_prepares_persistent_mount_targets_for_uid_1000():
    with open("Dockerfile") as f:
        dockerfile = f.read()
    assert "mkdir -p /app/data /audit" in dockerfile
    assert "chown -R appuser:appuser /app /audit" in dockerfile
    assert dockerfile.index("chown -R appuser:appuser /app /audit") < dockerfile.index("USER appuser")


def test_base_compose_no_vllm():
    """主编排文件不应包含 vLLM 服务（移到 gpu 覆盖层）。"""
    with open("docker-compose.yml") as f:
        config = yaml.safe_load(f)
    services = config.get("services", {})
    vllm_services = [s for s in services if "vllm" in s]
    assert len(vllm_services) == 0


def test_gpu_compose_has_vllm_services():
    """GPU 覆盖层应包含 vLLM 服务。"""
    if not os.path.exists("docker-compose.gpu.yml"):
        pytest.skip("docker-compose.gpu.yml not created yet")
    with open("docker-compose.gpu.yml") as f:
        config = yaml.safe_load(f)
    services = config.get("services", {})
    assert "vllm-gen-14b" in services
    assert "vllm-4b" in services


def test_cpu_compose_has_no_gpu():
    """CPU 覆盖层不应有任何 GPU 资源声明。"""
    if not os.path.exists("docker-compose.cpu.yml"):
        pytest.skip("docker-compose.cpu.yml not created yet")
    with open("docker-compose.cpu.yml") as f:
        content = f.read()
    assert "CUDA_VISIBLE_DEVICES" not in content


def test_experimental_microservices_are_opt_in_and_not_host_published():
    with open("docker-compose.microservices.yml") as f:
        services = yaml.safe_load(f)["services"]
    assert "api-gateway" in services
    assert "app" not in services
    for name, service in services.items():
        assert service["profiles"] == ["experimental-microservices"], name
        assert not service.get("ports"), name
        assert service.get("network_mode") != "host", name
    assert "--reload" not in services["api-gateway"]["command"]
