"""Evidence store tests."""

from evidence.store import EvidenceStore


def test_ingest_and_exists():
    store = EvidenceStore()
    item = store.ingest(
        payload=b"hello-world",
        source_host="127.0.0.1",
        artifact_type="process_list",
        payload_ref="/tmp/pl.txt",
    )
    assert item.evidence_id.startswith("ev-")
    assert store.exists(item.evidence_id)
    assert not store.exists("ev-missing")


def test_manifest():
    store = EvidenceStore()
    store.ingest(b"a", "host1", "port_map", "ref1")
    store.ingest(b"b", "host1", "bytecode", "ref2")
    m = store.manifest()
    assert len(m) == 2
    for v in m.values():
        assert "sha256" in v
        assert "source_host" in v
