"""Retention deletion cascade for primary and derived data stores."""

from typing import Any, Dict, Iterable, List, Optional, Set


class RetentionDataStore:
    def __init__(self, name: str):
        self.name = name
        self._records: Dict[str, Dict[str, Optional[str]]] = {}

    def put(
        self,
        workspace_id: str,
        record_id: str,
        source_id: Optional[str] = None,
    ) -> None:
        self._records.setdefault(workspace_id, {})[record_id] = source_id

    def has(self, workspace_id: str, record_id: str) -> bool:
        return record_id in self._records.get(workspace_id, {})

    def ids_for_sources(
        self,
        workspace_id: str,
        source_ids: Iterable[str],
    ) -> List[str]:
        source_set = set(source_ids)
        records = self._records.get(workspace_id, {})
        return sorted(
            record_id
            for record_id, source_id in records.items()
            if source_id in source_set or record_id in source_set
        )

    def stale_ids(
        self,
        workspace_id: str,
        live_source_ids: Set[str],
    ) -> List[str]:
        records = self._records.get(workspace_id, {})
        return sorted(
            record_id
            for record_id, source_id in records.items()
            if source_id and source_id not in live_source_ids
        )

    def delete_many(
        self,
        workspace_id: str,
        record_ids: Iterable[str],
    ) -> Dict[str, Any]:
        requested = list(dict.fromkeys(record_ids))
        records = self._records.setdefault(workspace_id, {})
        deleted = []
        missing = []
        for record_id in requested:
            if record_id in records:
                del records[record_id]
                deleted.append(record_id)
            else:
                missing.append(record_id)
        return {
            "store": self.name,
            "requested": requested,
            "deleted": deleted,
            "missing": missing,
            "complete": True,
        }

    def list_ids(self, workspace_id: str) -> List[str]:
        return sorted(self._records.get(workspace_id, {}))


class RetentionDeletionService:
    def __init__(
        self,
        primary_store: RetentionDataStore,
        derived_stores: Iterable[RetentionDataStore],
    ):
        self.primary_store = primary_store
        self.derived_stores = list(derived_stores)

    def build_manifest(
        self,
        workspace_id: str,
        artifact_ids: Iterable[str],
    ) -> Dict[str, Any]:
        primary_ids = list(dict.fromkeys(artifact_ids))
        stores = [{
            "store": self.primary_store.name,
            "data_class": "primary_artifacts",
            "ids": primary_ids,
        }]
        for store in self.derived_stores:
            stores.append({
                "store": store.name,
                "data_class": "derived_data",
                "ids": store.ids_for_sources(workspace_id, primary_ids),
            })
        return {"workspace_id": workspace_id, "stores": stores}

    def delete_workspace_artifacts(
        self,
        workspace_id: str,
        artifact_ids: Iterable[str],
    ) -> Dict[str, Any]:
        manifest = self.build_manifest(workspace_id, artifact_ids)
        completion = []
        for entry in manifest["stores"]:
            store = self._store_by_name(entry["store"])
            result = store.delete_many(workspace_id, entry["ids"])
            completion.append({
                "store": result["store"],
                "data_class": entry["data_class"],
                "deleted": result["deleted"],
                "missing": result["missing"],
                "complete": result["complete"],
            })
        return {"manifest": manifest, "completion": completion}

    def reconcile_workspace(self, workspace_id: str) -> Dict[str, Any]:
        live_primary_ids = set(self.primary_store.list_ids(workspace_id))
        completion = []
        for store in self.derived_stores:
            stale_ids = store.stale_ids(workspace_id, live_primary_ids)
            result = store.delete_many(workspace_id, stale_ids)
            completion.append({
                "store": result["store"],
                "data_class": "derived_data",
                "deleted": result["deleted"],
                "missing": result["missing"],
                "complete": result["complete"],
            })
        return {"workspace_id": workspace_id, "completion": completion}

    def _store_by_name(self, name: str) -> RetentionDataStore:
        if self.primary_store.name == name:
            return self.primary_store
        for store in self.derived_stores:
            if store.name == name:
                return store
        raise KeyError(f"unknown retention store: {name}")
