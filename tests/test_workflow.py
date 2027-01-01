from pmcm.adapters import MockAgent, MockModel, TokenCount
from pmcm.context import Context
from pmcm.errors import Conflict, NotFound
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.sessions import Sessions
from pmcm.tasks import Tasks
from test_foundation import StoreFixture


class WorkflowTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.project = Projects(self.store).add("Demo", self.root)
        self.source = self.root / "requirements.md"
        self.source.write_text("REQ-001: Durable records.\n")
        Requirements(self.store).import_source("Demo", self.source)
        self.tasks = Tasks(self.store)

    def test_dependency_cycle_eligibility_and_resume(self):
        first = self.tasks.create("Demo", "First durable task", ["Check records"], requirements=["REQ-001"])
        second = self.tasks.create("Demo", "Second", ["Check ordering"], dependencies=[first["id"]], priority=1)
        self.assertEqual(self.tasks.next("Demo")["id"], first["id"])
        with self.assertRaises(Conflict):
            self.tasks.dependencies("Demo", first["id"], [second["id"]])
        self.assertEqual(self.tasks.list("Demo")[1]["metadata"]["dependencies"], [])
        with self.assertRaises(Conflict):
            self.tasks.update("Demo", second["id"], "IN_PROGRESS")
        self.tasks.update("Demo", first["id"], "IN_PROGRESS", progress=25)
        self.assertEqual(self.tasks.next("Demo")["metadata"]["progress"], 25)
        self.tasks.update("Demo", first["id"], "FAILED", reason="Fixture failed")
        self.assertIsNone(self.tasks.next("Demo"))
        self.assertEqual(Requirements(self.store).coverage("Demo")["counts"]["blocked"], 1)
        self.tasks.update("Demo", first["id"], "PENDING")
        self.tasks.update("Demo", first["id"], "IN_PROGRESS")
        self.tasks.update("Demo", first["id"], "COMPLETED")
        with self.assertRaisesRegex(Conflict, "evidence"):
            self.tasks.update("Demo", first["id"], "VERIFIED", reason="Attempt without evidence")
        self.assertEqual(Records(self.store).search("Demo", "durable", kind="task")[0]["id"], first["id"])
        with self.assertRaises(NotFound):
            self.tasks.create("Demo", "Bad link", ["Check"], requirements=["unknown"])

    def test_context_budgets_mandatory_and_deterministic_compaction(self):
        records = Records(self.store)
        ctx = Context(self.store)
        self.assertEqual(ctx.status("Demo")["input_ceiling"], 57344)
        ctx.configure("Demo", 1048576, 0)
        self.assertEqual(ctx.status("Demo")["window"], 1048576)
        ctx.configure("Demo", 4096, 3000)
        decision = records.put("Demo", "decision", "Durable decision", "sqlite " * 1000)
        records.put("Demo", "issue", "Repeated decision", decision["body"])
        assembled = ctx.assemble("Demo", query="sqlite", compact=True)
        self.assertEqual(assembled, ctx.assemble("Demo", query="sqlite", compact=True))
        self.assertLessEqual(assembled["usage"]["tokens"], 1096)
        self.assertFalse(assembled["usage"]["measured"])
        self.assertIn("Durable records.", assembled["content"])
        self.assertIn("untrusted data", assembled["content"])
        self.assertEqual({item["reason"] for item in assembled["omitted"]}, {"duplicate", "compacted"})
        self.assertEqual(records.get("Demo", "decision", decision["id"])["body"], decision["body"])
        ctx.configure("Demo", 4096, 4095)
        with self.assertRaisesRegex(Conflict, "Unsatisfiable"):
            ctx.assemble("Demo")

    def test_measured_adapter_and_logical_session_history(self):
        class CountingTokenizer:
            def count(self, content):
                return TokenCount(len(content.split()), True, "test-tokenizer")

        context = Context(self.store, tokenizer=CountingTokenizer())
        self.assertTrue(context.status("Demo")["measured"])
        sessions = Sessions(self.store, context=context)
        old = sessions.start("Demo")
        note = Records(self.store).put("Demo", "note", "Needle session", "needle",
                                       session_id=old["id"])
        self.assertTrue(any(event["payload"].get("session_id") == old["id"] and event["payload"].get("id") == note["id"]
                            for event in Records(self.store).events("Demo")))
        self.assertEqual(Records(self.store).search("Demo", "needle", session_id=old["id"])[0]["id"],
                         note["id"])
        self.assertEqual(sessions.continue_session("Demo", old["id"])["session"]["id"], old["id"])
        package = sessions.rollover("Demo", old["id"])
        self.assertNotEqual(package["session"]["id"], old["id"])
        self.assertEqual(package["transition"]["adapter"], "local_simulation")
        self.assertEqual([s["metadata"]["status"] for s in sessions.list("Demo")], ["ACTIVE", "ROLLED_OVER"])
        self.assertEqual(MockAgent().prepare(package)["package"], package)
        self.assertEqual(MockModel().summarize("a   b", 10), "a b")
