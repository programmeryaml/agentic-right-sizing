from __future__ import annotations

from pathlib import Path

import yaml

from src.domain.models import Recommendation


class KustomizeAdapter:
    """Produces deterministic patch payloads for Kustomize overlays."""

    def build_patch(self, rec: Recommendation) -> dict[str, object]:
        return {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": rec.name, "namespace": rec.namespace},
            "spec": {
                "replicas": rec.proposed_replicas,
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": rec.name,
                                "resources": {
                                    "requests": {
                                        "cpu": f"{rec.proposed_cpu_request_millicores}m",
                                        "memory": f"{rec.proposed_memory_request_mib}Mi",
                                    },
                                    "limits": {
                                        "cpu": f"{rec.proposed_cpu_limit_millicores}m",
                                        "memory": f"{rec.proposed_memory_limit_mib}Mi",
                                    },
                                },
                            }
                        ]
                    }
                },
            },
        }

    def write_patch_file(self, manifest_root: Path, rec: Recommendation) -> Path:
        namespace_dir = manifest_root / rec.namespace
        namespace_dir.mkdir(parents=True, exist_ok=True)

        patch_name = f"{rec.name}-right-sizing-patch.yaml"
        patch_path = namespace_dir / patch_name

        patch_payload = self.build_patch(rec)
        patch_path.write_text(yaml.safe_dump(patch_payload, sort_keys=False), encoding="utf-8")

        kustomization_path = namespace_dir / "kustomization.yaml"
        if not kustomization_path.exists():
            kustomization = {
                "apiVersion": "kustomize.config.k8s.io/v1beta1",
                "kind": "Kustomization",
                "patchesStrategicMerge": [patch_name],
            }
            kustomization_path.write_text(
                yaml.safe_dump(kustomization, sort_keys=False),
                encoding="utf-8",
            )
            return patch_path

        current = yaml.safe_load(kustomization_path.read_text(encoding="utf-8"))
        if not isinstance(current, dict):
            raise ValueError(f"Invalid kustomization file: {kustomization_path}")

        patches = current.get("patchesStrategicMerge")
        if patches is None:
            current["patchesStrategicMerge"] = [patch_name]
        elif isinstance(patches, list) and patch_name not in patches:
            patches.append(patch_name)

        kustomization_path.write_text(yaml.safe_dump(current, sort_keys=False), encoding="utf-8")
        return patch_path
