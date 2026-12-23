import Typography from "@mui/material/Typography";
import { useLoaderData } from "react-router";
import { Panel } from "../components";
import { Markdown } from "../Markdown";

export function InstructionsPage() {
  const text = useLoaderData<string>();
  return (
    <>
      <Typography variant="h1" sx={{ mb: 1 }}>
        The agent's instructions
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        Read only. The agent fetches these from the backend for every claim.
      </Typography>
      <Panel>
        <Markdown text={text} label="Instructions" />
      </Panel>
    </>
  );
}
