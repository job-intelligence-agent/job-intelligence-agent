from agents.base_agent import BaseAgent


class OrchestratorAgent(BaseAgent):
    agent_name = "orchestrator"

    async def run(self, scan_id: int, context: dict):
        check = self.preflight("start_scan", context)
        if not check.get("go"):
            raise RuntimeError(check.get("reason"))
        self.logger.info("scan_started", scan_id=scan_id)
        # TODO: route to resume → scrape → nlp → displacement → gap → report
