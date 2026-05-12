from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass

from src.domain.models import ClusterDeployment


@dataclass(frozen=True)
class KubernetesSettings:
    context: str | None


class KubernetesAdapter:
    """Discovers deployment inventory from the active Kubernetes context."""

    def __init__(self, settings: KubernetesSettings) -> None:
        self.settings = settings

    def _kubectl(self, args: list[str]) -> dict[str, object]:
        base = ["kubectl"]
        if self.settings.context:
            base.extend(["--context", self.settings.context])
        base.extend(args)

        result = subprocess.run(base, check=True, capture_output=True, text=True)
        parsed = json.loads(result.stdout)
        if not isinstance(parsed, dict):
            raise ValueError("kubectl output is not a JSON object")
        return parsed

    @staticmethod
    def _cpu_to_millicores(quantity: str | None) -> int:
        if not quantity:
            return 0
        value = quantity.strip()
        if value.endswith("m"):
            return int(float(value[:-1]))
        return int(float(value) * 1000)

    @staticmethod
    def _memory_to_mib(quantity: str | None) -> int:
        if not quantity:
            return 0
        value = quantity.strip()
        units = {
            "Ki": 1 / 1024,
            "Mi": 1,
            "Gi": 1024,
            "Ti": 1024 * 1024,
            "K": 1 / 1000,
            "M": 1,
            "G": 1000,
        }
        for suffix, multiplier in units.items():
            if value.endswith(suffix):
                number = float(value[: -len(suffix)])
                return int(number * multiplier)
        return int(float(value) / (1024 * 1024))

    @staticmethod
    def _is_stateless(spec: dict[str, object]) -> bool:
        template = spec.get("template", {})
        if not isinstance(template, dict):
            return True
        pod_spec = template.get("spec", {})
        if not isinstance(pod_spec, dict):
            return True

        volumes = pod_spec.get("volumes", [])
        if not isinstance(volumes, list):
            return True

        for volume in volumes:
            if not isinstance(volume, dict):
                continue
            if "persistentVolumeClaim" in volume:
                return False
        return True

    def _hpa_targets(self) -> set[str]:
        payload = self._kubectl(["get", "hpa", "-A", "-o", "json"])
        items = payload.get("items", [])
        if not isinstance(items, list):
            return set()

        targets: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            metadata = item.get("metadata", {})
            spec = item.get("spec", {})
            if not isinstance(metadata, dict) or not isinstance(spec, dict):
                continue
            namespace = metadata.get("namespace")
            target = spec.get("scaleTargetRef", {})
            if not isinstance(target, dict):
                continue
            kind = target.get("kind")
            name = target.get("name")
            if kind == "Deployment" and isinstance(namespace, str) and isinstance(name, str):
                targets.add(f"{namespace}/{name}")
        return targets

    def fetch_deployments(self) -> list[ClusterDeployment]:
        hpa_targets = self._hpa_targets()
        payload = self._kubectl(["get", "deploy", "-A", "-o", "json"])
        items = payload.get("items", [])
        if not isinstance(items, list):
            return []

        deployments: list[ClusterDeployment] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            metadata = item.get("metadata", {})
            spec = item.get("spec", {})
            if not isinstance(metadata, dict) or not isinstance(spec, dict):
                continue

            namespace = metadata.get("namespace")
            name = metadata.get("name")
            if not isinstance(namespace, str) or not isinstance(name, str):
                continue

            replicas = spec.get("replicas", 1)
            if not isinstance(replicas, int):
                replicas = 1

            template = spec.get("template", {})
            if not isinstance(template, dict):
                continue
            pod_spec = template.get("spec", {})
            if not isinstance(pod_spec, dict):
                continue
            containers = pod_spec.get("containers", [])
            if not isinstance(containers, list) or len(containers) == 0:
                continue

            total_cpu_req = 0
            total_mem_req = 0
            total_cpu_lim = 0
            total_mem_lim = 0
            for container in containers:
                if not isinstance(container, dict):
                    continue
                resources = container.get("resources", {})
                if not isinstance(resources, dict):
                    continue
                requests = resources.get("requests", {})
                limits = resources.get("limits", {})
                if not isinstance(requests, dict):
                    requests = {}
                if not isinstance(limits, dict):
                    limits = {}
                total_cpu_req += self._cpu_to_millicores(requests.get("cpu"))
                total_mem_req += self._memory_to_mib(requests.get("memory"))
                total_cpu_lim += self._cpu_to_millicores(limits.get("cpu"))
                total_mem_lim += self._memory_to_mib(limits.get("memory"))

            key = f"{namespace}/{name}"
            deployments.append(
                ClusterDeployment(
                    namespace=namespace,
                    name=name,
                    is_stateless=self._is_stateless(spec),
                    has_hpa=key in hpa_targets,
                    current_replicas=replicas,
                    cpu_request_millicores=max(total_cpu_req, 1),
                    memory_request_mib=max(total_mem_req, 1),
                    cpu_limit_millicores=max(total_cpu_lim, max(total_cpu_req, 1)),
                    memory_limit_mib=max(total_mem_lim, max(total_mem_req, 1)),
                )
            )

        return deployments
