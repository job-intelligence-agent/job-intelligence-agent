from agents.base_agent import BaseAgent


class ReportAgent(BaseAgent):
    agent_name = "report"

    async def run(self, frequency_data, displacement_data, gap_data) -> dict:
        check = self.preflight("assemble", {
            "frequency_data": frequency_data,
            "displacement_data": displacement_data,
            "gap_data": gap_data,
        })
        # TODO: assemble final report structure
        report = {}
        return report
