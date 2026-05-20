from src.data.retention import RetentionDataStore, RetentionDeletionService


class TestRetentionDeletionService:
    def setup_method(self):
        self.artifacts = RetentionDataStore("artifacts")
        self.embeddings = RetentionDataStore("embeddings")
        self.indexes = RetentionDataStore("search_indexes")
        self.service = RetentionDeletionService(
            self.artifacts,
            [self.embeddings, self.indexes],
        )

    def test_delete_cascades_to_primary_and_derived_stores(self):
        self.artifacts.put("workspace-1", "artifact-1")
        self.embeddings.put(
            "workspace-1",
            "embedding-1",
            source_id="artifact-1",
        )
        self.indexes.put("workspace-1", "index-1", source_id="artifact-1")

        result = self.service.delete_workspace_artifacts(
            "workspace-1",
            ["artifact-1"],
        )

        assert not self.artifacts.has("workspace-1", "artifact-1")
        assert not self.embeddings.has("workspace-1", "embedding-1")
        assert not self.indexes.has("workspace-1", "index-1")
        assert [entry["store"] for entry in result["completion"]] == [
            "artifacts",
            "embeddings",
            "search_indexes",
        ]
        assert all(entry["complete"] for entry in result["completion"])

    def test_manifest_records_every_affected_data_store(self):
        self.artifacts.put("workspace-1", "artifact-1")
        self.embeddings.put(
            "workspace-1",
            "embedding-1",
            source_id="artifact-1",
        )

        manifest = self.service.build_manifest("workspace-1", ["artifact-1"])

        assert manifest == {
            "workspace_id": "workspace-1",
            "stores": [
                {
                    "store": "artifacts",
                    "data_class": "primary_artifacts",
                    "ids": ["artifact-1"],
                },
                {
                    "store": "embeddings",
                    "data_class": "derived_data",
                    "ids": ["embedding-1"],
                },
                {
                    "store": "search_indexes",
                    "data_class": "derived_data",
                    "ids": [],
                },
            ],
        }

    def test_reconciliation_removes_stale_derived_records(self):
        self.artifacts.put("workspace-1", "artifact-live")
        self.embeddings.put(
            "workspace-1",
            "embedding-live",
            source_id="artifact-live",
        )
        self.embeddings.put(
            "workspace-1",
            "embedding-stale",
            source_id="artifact-deleted",
        )

        result = self.service.reconcile_workspace("workspace-1")

        assert self.embeddings.has("workspace-1", "embedding-live")
        assert not self.embeddings.has("workspace-1", "embedding-stale")
        assert result["completion"][0]["deleted"] == ["embedding-stale"]

    def test_deletion_is_idempotent_for_missing_records(self):
        result = self.service.delete_workspace_artifacts(
            "workspace-1",
            ["missing-artifact"],
        )

        assert result["completion"][0]["missing"] == ["missing-artifact"]
        assert all(entry["complete"] for entry in result["completion"])
