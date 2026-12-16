from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_docker_configuration_contains_api_and_ui_services() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "api:" in compose
    assert "ui:" in compose
    assert "8001:8001" in compose
    assert "8502:8502" in compose
    assert "condition: service_healthy" in compose


def test_dockerfile_installs_project_and_exposes_services() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.11-slim" in dockerfile
    assert "pip install --no-cache-dir ." in dockerfile
    assert "EXPOSE 8001 8502" in dockerfile


def test_dockerignore_excludes_secrets() -> None:
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert ".env" in dockerignore


def test_compose_defines_optional_neo4j_profile() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "neo4j:" in compose
    assert 'profiles: ["graph"]' in compose
    assert "7474:7474" in compose
    assert "7687:7687" in compose
    assert "neo4j_data:" in compose
