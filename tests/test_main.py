"""Tests for main module."""

import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock, mock_open, patch

import pytest

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from check_contribution_action.main import (  # noqa: E402
    load_event_data,
    main,
    needs_commit_checks,
    needs_github_client,
    run_checks,
)
from check_contribution_action.models import CheckResult, ValidationResult  # noqa: E402


class TestLoadEventData:
    """Test cases for event payload loading."""

    @patch.dict(os.environ, {"GITHUB_EVENT_PATH": "/fake/event/path"})
    @patch(
        "builtins.open",
        new_callable=mock_open,
        read_data='{"pull_request": {"number": 1}}',
    )
    def test_load_event_data_success(self, mock_file):
        """Test successful event payload loading."""
        event_data = load_event_data()
        assert event_data["pull_request"]["number"] == 1
        mock_file.assert_called_once_with("/fake/event/path", encoding="utf-8")

    @patch.dict(os.environ, {}, clear=True)
    def test_load_event_data_missing_path(self):
        """Test missing GITHUB_EVENT_PATH exits."""
        with pytest.raises(SystemExit) as exc_info:
            load_event_data()
        assert exc_info.value.code == 1


def make_event_data(
    *,
    login: str = "testuser",
    user_type: str = "User",
    assignees: list[str] | None = None,
) -> dict:
    return {
        "pull_request": {
            "number": 123,
            "user": {"login": login, "type": user_type},
            "assignees": [{"login": assignee} for assignee in assignees or []],
            "head": {
                "repo": {"full_name": "owner/repo"},
                "sha": "headsha1234567890123456789012345678901234",
            },
            "base": {
                "sha": "basesha1234567890123456789012345678901234",
            },
        },
        "repository": {"full_name": "owner/repo"},
    }


def configure_author_skip(
    mock_config: Mock,
    *,
    login: str = "testuser",
    user_type: str = "User",
) -> dict:
    """Configure author-skip settings and return matching event payload data."""
    mock_config.skip_bot_authors = True
    mock_config.skip_users = []
    return make_event_data(login=login, user_type=user_type)


class TestMain:
    """Test cases for main function."""

    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_no_enabled_checks(self, mock_file, mock_config_class):
        """Test that no enabled checks exits with an error."""
        mock_file.return_value.read.return_value = json.dumps(make_event_data())
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = False
        mock_config.skip_bot_authors = True
        mock_config.skip_users = []

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_validation_passes(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test successful validation exits with code 0."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_signature"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = False
        mock_config.github_token = "token"
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config)
        )
        mock_repo = Mock()
        mock_pull_request = Mock()
        mock_github_class.return_value.get_repo.return_value = mock_repo
        mock_repo.get_pull.return_value = mock_pull_request
        mock_run_checks.return_value = ValidationResult(passed=True, results=[])

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0
        mock_run_checks.assert_called_once()

    @patch("check_contribution_action.main.PrManager")
    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_validation_fails_with_github(
        self,
        mock_file,
        mock_config_class,
        mock_github_class,
        mock_run_checks,
        mock_pr_manager_class,
    ):
        """Test failed validation posts comment and exits with code 1."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["issue_reference"]
        mock_config.check_issue_reference = True
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = False
        mock_config.check_commit_sign_off = False
        mock_config.github_token = "token"
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config)
        )

        mock_repo = Mock()
        mock_pull_request = Mock()
        mock_github_class.return_value.get_repo.return_value = mock_repo
        mock_repo.get_pull.return_value = mock_pull_request

        mock_run_checks.return_value = ValidationResult(
            passed=False,
            results=[
                CheckResult(
                    name="issue_reference",
                    passed=False,
                    reason=(
                        "No linked issue or valid closing issue reference in PR description"
                    ),
                )
            ],
        )

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1
        mock_pr_manager_class.return_value.handle_validation_failure.assert_called_once()

    @patch("check_contribution_action.main.PrManager")
    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_commit_failure_uses_pr_manager(
        self,
        mock_file,
        mock_config_class,
        mock_github_class,
        mock_run_checks,
        mock_pr_manager_class,
    ):
        """Test commit check failures use the PR manager when GitHub is available."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_signature"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = False
        mock_config.github_token = "token"
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config)
        )

        mock_repo = Mock()
        mock_pull_request = Mock()
        mock_github_class.return_value.get_repo.return_value = mock_repo
        mock_repo.get_pull.return_value = mock_pull_request

        mock_run_checks.return_value = ValidationResult(
            passed=False,
            results=[
                CheckResult(
                    name="commit_signature",
                    passed=False,
                    reason="Unsigned commits",
                    details=["abc123"],
                )
            ],
        )

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1
        mock_pr_manager_class.return_value.handle_validation_failure.assert_called_once()

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_skips_bot_author(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test bot-authored PRs exit successfully without calling GitHub."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_signature"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = False
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(
                mock_config,
                login="dependabot[bot]",
                user_type="Bot",
            )
        )

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0
        mock_github_class.assert_not_called()
        mock_run_checks.assert_not_called()

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_skips_user_in_skip_list(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test skip-list authors exit successfully without calling GitHub."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_signature"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = False
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config, login="allowed-bot")
        )
        mock_config.skip_users = ["allowed-bot"]

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0
        mock_github_class.assert_not_called()
        mock_run_checks.assert_not_called()

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_skips_when_assignee_is_in_skip_list(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test a skip-list assignee exits successfully without closing the PR."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_sign_off"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = True
        mock_file.return_value.read.return_value = json.dumps(
            make_event_data(login="contributor", assignees=["maintainer"])
        )
        mock_config.skip_bot_authors = True
        mock_config.skip_users = ["maintainer"]

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0
        mock_github_class.assert_not_called()
        mock_run_checks.assert_not_called()

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_validates_bot_when_skip_bot_authors_disabled(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test bot PRs are validated when skip_bot_authors is false."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["commit_signature"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = True
        mock_config.check_commit_sign_off = False
        mock_config.github_token = "token"
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(
                mock_config,
                login="dependabot[bot]",
                user_type="Bot",
            )
        )
        mock_config.skip_bot_authors = False

        mock_repo = Mock()
        mock_pull_request = Mock()
        mock_github_class.return_value.get_repo.return_value = mock_repo
        mock_repo.get_pull.return_value = mock_pull_request
        mock_run_checks.return_value = ValidationResult(passed=True, results=[])

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 0
        mock_run_checks.assert_called_once()

    @patch.dict(os.environ, {}, clear=True)
    @patch("check_contribution_action.main.Config")
    def test_main_missing_event_path(self, mock_config_class):
        """Test main execution with missing GITHUB_EVENT_PATH."""
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1

    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {
            "GITHUB_EVENT_PATH": "/fake/event/path",
            "INPUT_GITHUB_TOKEN": "test_token",
            "INPUT_CHECK_FOR": "issue_reference",
        },
    )
    def test_main_no_pull_request_data(self, mock_file):
        """Test main execution with no pull request data in event."""
        event_data = {"repository": {"full_name": "test/repo"}}
        mock_file.return_value.read.return_value = json.dumps(event_data)

        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1

    @patch("check_contribution_action.main.Config")
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_config_error(self, mock_config_class):
        """Test main execution with configuration error."""
        mock_config_class.side_effect = ValueError("Config error")

        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1

    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_validation_fails_without_github_client(
        self, mock_file, mock_config_class, mock_github_class, mock_run_checks
    ):
        """Test failed validation logs errors when no GitHub client is used."""
        mock_config = mock_config_class.return_value
        mock_config.has_enabled_checks = True
        mock_config.enabled_check_names.return_value = ["issue_reference"]
        mock_config.check_issue_reference = False
        mock_config.check_issue_assignee = False
        mock_config.target_branches = []
        mock_config.check_target_branch = False
        mock_config.check_commit_signature = False
        mock_config.check_commit_sign_off = False
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config)
        )

        mock_run_checks.return_value = ValidationResult(
            passed=False,
            results=[
                CheckResult(
                    name="issue_reference",
                    passed=False,
                    reason=(
                        "No linked issue or valid closing issue reference in PR description"
                    ),
                    details=["extra detail"],
                )
            ],
        )

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1
        mock_github_class.assert_not_called()

    @pytest.mark.parametrize("has_policy_failure", [False, True])
    @patch("check_contribution_action.main.run_checks")
    @patch("check_contribution_action.main.Github")
    @patch("check_contribution_action.main.Config")
    @patch("builtins.open", new_callable=mock_open)
    @patch.dict(
        os.environ,
        {"GITHUB_EVENT_PATH": "/fake/event/path", "INPUT_GITHUB_TOKEN": "test_token"},
    )
    def test_main_lookup_error_does_not_close_pr(
        self,
        mock_file,
        mock_config_class,
        mock_github_class,
        mock_run_checks,
        has_policy_failure,
    ):
        """Test lookup errors fail the run without commenting on or closing the PR."""
        mock_config = mock_config_class.return_value
        mock_config.close_on = ["issue_reference"]
        mock_config.error_message_header = "Header"
        mock_config.errors = {}
        mock_config.github_token = "token"
        mock_file.return_value.read.return_value = json.dumps(
            configure_author_skip(mock_config)
        )
        pull_request = mock_github_class.return_value.get_repo.return_value.get_pull()

        results = [CheckResult(name="issue_reference", passed=False, is_error=True)]
        if has_policy_failure:
            results.append(
                CheckResult(name="commit_sign_off", passed=False, reason="Missing")
            )
        mock_run_checks.return_value = ValidationResult(passed=False, results=results)

        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1
        pull_request.edit.assert_not_called()
        if has_policy_failure:
            pull_request.create_issue_comment.assert_called_once_with(
                "Header\n\n- commit_sign_off: Missing"
            )
        else:
            pull_request.create_issue_comment.assert_not_called()


class TestOrchestration:
    """Test cases for check orchestration helpers."""

    def test_needs_commit_checks(self):
        """Test commit inspection follows signature and sign-off flags."""
        config = Mock()
        config.check_commit_signature = True
        config.check_commit_sign_off = False
        assert needs_commit_checks(config) is True

        config.check_commit_signature = False
        config.check_commit_sign_off = False
        assert needs_commit_checks(config) is False

    def test_needs_github_client(self):
        """Test GitHub client detection follows enabled checks."""
        config = Mock()
        config.check_issue_reference = False
        config.check_issue_assignee = False
        config.check_target_branch = False
        config.check_commit_signature = False
        config.check_commit_sign_off = False
        assert needs_github_client(config) is False

        config.check_target_branch = True
        assert needs_github_client(config) is True

        config.check_target_branch = False
        config.check_commit_sign_off = True
        assert needs_github_client(config) is True

    @patch("check_contribution_action.main.load_pull_request_commits")
    def test_run_checks_runs_enabled_checks_only(self, mock_load_commits):
        """Test orchestrator runs only enabled checks."""
        mock_load_commits.return_value = []
        config = Mock()
        config.check_issue_reference = False
        config.check_issue_assignee = False
        config.target_branches = []
        config.check_commit_signature = True
        config.check_commit_sign_off = False

        signature_check = Mock()
        signature_check.name = "commit_signature"
        signature_check.is_enabled.return_value = True
        signature_check.run.return_value = CheckResult(
            name="commit_signature", passed=True
        )

        issue_check = Mock()
        issue_check.name = "issue"
        issue_check.is_enabled.return_value = False

        pull_request = Mock()

        with patch(
            "check_contribution_action.main.ALL_CHECKS",
            [issue_check, signature_check],
        ):
            result = run_checks(config, pull_request=pull_request)

        assert result.passed is True
        signature_check.run.assert_called_once()
        issue_check.run.assert_not_called()
        mock_load_commits.assert_called_once_with(pull_request)
