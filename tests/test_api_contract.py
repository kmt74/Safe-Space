import pytest
from conftest import comment, login

from backend import accounts


def test_every_api_success_has_a_json_schema(client):
    spec = client.get("/openapi.json").json()
    operations = 0
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            operations += 1
            successes = [
                response
                for status, response in operation["responses"].items()
                if status.startswith("2")
            ]
            assert successes, (method, path)
            for response in successes:
                schema = response.get("content", {}).get("application/json", {}).get("schema")
                assert schema and ("$ref" in schema or schema.get("type") == "array"), (
                    method,
                    path,
                )
    assert operations == 52


@pytest.mark.parametrize(
    ("method", "path", "status", "schema_name", "is_list"),
    [
        ("post", "/api/auth/register", "201", "UserResponse", False),
        ("post", "/api/auth/login", "200", "UserResponse", False),
        ("get", "/api/auth/me", "200", "UserResponse", False),
        ("get", "/api/comments", "200", "FeedItem", True),
        ("post", "/api/comments", "201", "CommentDetail", False),
        ("post", "/api/comments/{comment_id}/moderate", "200", "CaseResponse", False),
        ("get", "/api/policy", "200", "ActivePolicyResponse", False),
        ("post", "/api/policy", "200", "PolicyResponse", False),
        ("get", "/api/cases", "200", "CaseResponse", True),
        ("get", "/api/cases/{case_id}", "200", "CaseResponse", False),
        ("post", "/api/cases/{case_id}/open", "200", "CaseResponse", False),
        ("post", "/api/cases/{case_id}/decision", "200", "CaseResponse", False),
        ("get", "/api/cases/{case_id}/briefs", "200", "BriefResponse", True),
        ("get", "/api/notifications", "200", "NotificationResponse", True),
        ("get", "/api/account/moderation", "200", "AccountModerationResponse", False),
        ("get", "/api/moderation/spam-summary", "200", "SpamSummaryResponse", False),
        ("get", "/api/moderation/bans", "200", "BannedAccountsResponse", False),
        (
            "post",
            "/api/account/moderation/{action_id}/appeal",
            "201",
            "AccountAppealResponse",
            False,
        ),
    ],
)
def test_client_routes_publish_json_schemas(client, method, path, status, schema_name, is_list):
    spec = client.get("/openapi.json").json()
    response = spec["paths"][path][method]["responses"][status]
    schema = response["content"]["application/json"]["schema"]
    if is_list:
        assert schema["type"] == "array"
        schema = schema["items"]
    assert schema["$ref"] == f"#/components/schemas/{schema_name}"
    assert spec["components"]["schemas"][schema_name]["required"]


def test_response_validation_rejects_missing_and_wrong_type_fields(client, monkeypatch):
    account = login(client)
    account.pop("name")
    account["role"] = 42
    monkeypatch.setattr(accounts, "public_user", lambda _: account)

    response = client.get("/api/auth/me")

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "Phản hồi của máy chủ không hợp lệ."}


def test_personal_feed_keeps_private_fields_absent_from_someone_elses_repost(client):
    login(client, "other@test.local")
    repost = comment(client, "Thank you for sharing your thoughts.", key="json-contract-repost")
    login(client)
    own = comment(client, "I appreciate your thoughtful feedback.", key="json-contract-own")
    assert client.put(f"/api/comments/{repost['id']}/repost").status_code == 200

    response = client.get("/api/comments/mine?include_reposts=true")

    assert response.status_code == 200
    items = {item["id"]: item for item in response.json()}
    assert {"prediction", "reanalysis", "case_id", "decisions"} <= items[own["id"]].keys()
    assert not {"prediction", "reanalysis", "case_id", "decisions"} & items[repost["id"]].keys()
