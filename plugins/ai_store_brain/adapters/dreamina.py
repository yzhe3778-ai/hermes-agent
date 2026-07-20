"""Dreamina CLI adapter with help-first validation and strict submit semantics."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Callable


class DreaminaAdapterError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message[:500])
        self.code = code


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


def _default_runner(argv: list[str]) -> CommandResult:
    result = subprocess.run(
        argv,
        capture_output=True,
        check=False,
        text=True,
        timeout=120,
    )
    return CommandResult(result.returncode, result.stdout, result.stderr)


def _json_result(output: str) -> dict[str, Any]:
    stripped = output.strip()
    if not stripped:
        raise DreaminaAdapterError(
            "DREAMINA_INVALID_RESPONSE", "即梦 CLI 没有返回任务结果。"
        )
    try:
        value = json.loads(stripped)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    for line in reversed(stripped.splitlines()):
        try:
            value = json.loads(line)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    raise DreaminaAdapterError(
        "DREAMINA_INVALID_RESPONSE", "即梦 CLI 返回格式无法识别。"
    )


class DreaminaCliAdapter:
    def __init__(
        self,
        *,
        executable: str | None = None,
        runner: Callable[[list[str]], CommandResult] = _default_runner,
    ) -> None:
        self.executable = executable or shutil.which("dreamina") or ""
        self.runner = runner

    def health(self) -> str:
        return "ready" if self.executable else "blocked"

    def _run(self, arguments: list[str]) -> CommandResult:
        if not self.executable:
            raise DreaminaAdapterError(
                "DREAMINA_UNAVAILABLE", "本机没有找到 dreamina CLI。"
            )
        try:
            return self.runner([self.executable, *arguments])
        except (OSError, subprocess.TimeoutExpired):
            raise DreaminaAdapterError(
                "DREAMINA_UNAVAILABLE", "即梦 CLI 当前无法运行。"
            ) from None

    def submit_text_to_image(
        self,
        *,
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
    ) -> dict[str, Any]:
        help_result = self._run(["text2image", "-h"])
        if help_result.returncode != 0:
            raise DreaminaAdapterError(
                "DREAMINA_UNAVAILABLE", "无法读取即梦文生图能力说明。"
            )
        if model_ref not in help_result.stdout:
            raise DreaminaAdapterError(
                "DREAMINA_MODEL_UNSUPPORTED",
                f"当前 text2image 不支持模型 {model_ref}。",
            )
        arguments = [
            "text2image",
            f"--prompt={prompt}",
            f"--model_version={model_ref}",
            f"--ratio={aspect_ratio}",
            f"--generate_num={count}",
        ]
        if model_ref == "5.0":
            arguments.append("--resolution_type=2k")
        result = self._run(arguments)
        payload = _json_result(result.stdout)
        submit_id = payload.get("submit_id") or payload.get("submitId")
        gen_status = payload.get("gen_status") or payload.get("genStatus")
        if not submit_id or gen_status not in {"querying", "success"}:
            reason = payload.get("fail_reason") or payload.get("failReason")
            message = str(reason or "即梦任务提交未返回有效 submit_id。")
            raise DreaminaAdapterError("DREAMINA_SUBMIT_FAILED", message)
        return {
            "gen_status": gen_status,
            "submit_id": str(submit_id),
        }

    def submit_image_to_image(
        self,
        *,
        image_paths: list[str],
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
    ) -> dict[str, Any]:
        if not 1 <= len(image_paths) <= 10:
            raise DreaminaAdapterError(
                "DREAMINA_INVALID_REQUEST", "即梦参考图必须为 1 到 10 张。"
            )
        help_result = self._run(["image2image", "-h"])
        if help_result.returncode != 0:
            raise DreaminaAdapterError(
                "DREAMINA_UNAVAILABLE", "无法读取即梦图生图能力说明。"
            )
        if model_ref not in help_result.stdout:
            raise DreaminaAdapterError(
                "DREAMINA_MODEL_UNSUPPORTED",
                f"当前 image2image 不支持模型 {model_ref}。",
            )
        arguments = [
            "image2image",
            *[f"--images={image_path}" for image_path in image_paths],
            f"--prompt={prompt}",
            f"--model_version={model_ref}",
            f"--ratio={aspect_ratio}",
            f"--generate_num={count}",
        ]
        if model_ref == "5.0":
            arguments.append("--resolution_type=2k")
        result = self._run(arguments)
        payload = _json_result(result.stdout)
        submit_id = payload.get("submit_id") or payload.get("submitId")
        gen_status = payload.get("gen_status") or payload.get("genStatus")
        if not submit_id or gen_status not in {"querying", "success"}:
            reason = payload.get("fail_reason") or payload.get("failReason")
            raise DreaminaAdapterError(
                "DREAMINA_SUBMIT_FAILED",
                str(reason or "即梦图生图任务未返回有效 submit_id。"),
            )
        return {"gen_status": gen_status, "submit_id": str(submit_id)}

    def query_result(
        self, submit_id: str, *, download_dir: str | None = None
    ) -> dict[str, Any]:
        arguments = ["query_result", f"--submit_id={submit_id}"]
        if download_dir:
            arguments.append(f"--download_dir={download_dir}")
        result = self._run(arguments)
        payload = _json_result(result.stdout)
        gen_status = payload.get("gen_status") or payload.get("genStatus")
        if gen_status not in {"querying", "success", "fail"}:
            raise DreaminaAdapterError(
                "DREAMINA_INVALID_RESPONSE", "即梦任务状态无法识别。"
            )
        result_json = payload.get("result_json") or payload.get("resultJson") or {}
        if isinstance(result_json, str):
            try:
                result_json = json.loads(result_json)
            except json.JSONDecodeError:
                result_json = {}
        nested_images = (
            result_json.get("images", []) if isinstance(result_json, dict) else []
        )
        outputs = payload.get("outputs") or payload.get("result_list") or nested_images
        return {
            "fail_reason": payload.get("fail_reason") or payload.get("failReason"),
            "gen_status": gen_status,
            "outputs": [item for item in outputs if isinstance(item, dict)],
            "submit_id": submit_id,
        }

    def credit_balance(self) -> int:
        result = self._run(["user_credit"])
        payload = _json_result(result.stdout)
        raw_balance = payload.get("total_credit") or payload.get("totalCredit")
        if isinstance(raw_balance, bool):
            raw_balance = None
        try:
            balance = int(raw_balance)
        except (TypeError, ValueError):
            raise DreaminaAdapterError(
                "DREAMINA_INVALID_RESPONSE", "即梦积分余额格式无法识别。"
            ) from None
        if balance < 0:
            raise DreaminaAdapterError(
                "DREAMINA_INVALID_RESPONSE", "即梦积分余额格式无法识别。"
            )
        return balance
