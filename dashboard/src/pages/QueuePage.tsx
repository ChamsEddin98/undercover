import Box from "@mui/material/Box";
import Paper from "@mui/material/Paper";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableContainer from "@mui/material/TableContainer";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";
import { useState } from "react";
import { Link, useLoaderData, useRevalidator } from "react-router";
import type { ClaimRow, ClaimState, Run } from "../api";
import { DecisionChip, StateChip } from "../components";
import { useLiveEvents } from "../live";
import type { QueueData } from "../loaders";
import { date, label, money } from "../format";
import { fontMono, stateColor } from "../theme";
import { RunPanel } from "./RunPanel";

const STATES: ClaimState[] = [
  "waiting",
  "in_progress",
  "awaiting_signoff",
  "decided",
  "needs_handler",
];

function Counts({ claims }: Readonly<{ claims: ClaimRow[] }>) {
  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(5, 1fr)" },
        gap: 2,
        mb: 3,
      }}
    >
      {STATES.map((state) => (
        <Paper key={state} sx={{ p: 2.5 }}>
          <Box
            sx={{
              width: 10,
              height: 10,
              borderRadius: "50%",
              bgcolor: stateColor[state].bg,
              mb: 1,
            }}
          />
          <Typography
            sx={{ fontFamily: fontMono, fontSize: "1.8rem" }}
            aria-label={`${stateColor[state].label} count`}
          >
            {claims.filter((claim) => claim.state === state).length}
          </Typography>
          <Typography color="text.secondary">
            {stateColor[state].label}
          </Typography>
        </Paper>
      ))}
    </Box>
  );
}

export function QueuePage() {
  const {
    loadedAt,
    claims: loaded,
    run: loadedRun,
  } = useLoaderData<QueueData>();
  const revalidator = useRevalidator();
  const [updates, setUpdates] = useState<Record<string, ClaimRow>>({});
  const [liveRun, setLiveRun] = useState<Run | null>(null);
  useLiveEvents(loadedAt, {
    claim_updated: (claim) => {
      setUpdates((current) => ({ ...current, [claim.claim_id]: claim }));
    },
    run_updated: (run) => {
      setLiveRun((current) =>
        current && current.run_id > run.run_id ? current : run,
      );
    },
    reload: () => {
      setUpdates({});
      setLiveRun(null);
      void revalidator.revalidate();
    },
  });
  const rows = loaded.map((claim) => updates[claim.claim_id] ?? claim);
  const run =
    liveRun && (!loadedRun || liveRun.run_id >= loadedRun.run_id)
      ? liveRun
      : loadedRun;
  return (
    <>
      <Typography variant="h1" sx={{ mb: 3 }}>
        Claims queue
      </Typography>
      <Counts claims={rows} />
      {run && (
        <Box sx={{ mb: 3 }}>
          <RunPanel run={run} />
        </Box>
      )}
      <TableContainer component={Paper}>
        <Table aria-label="Claims">
          <TableHead>
            <TableRow>
              <TableCell>Claim</TableCell>
              <TableCell>Type</TableCell>
              <TableCell>Summary</TableCell>
              <TableCell>Submitted</TableCell>
              <TableCell align="right">Claimed</TableCell>
              <TableCell>State</TableCell>
              <TableCell>Decision</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((claim) => (
              <TableRow key={claim.claim_id} hover>
                <TableCell sx={{ fontFamily: fontMono, whiteSpace: "nowrap" }}>
                  <Box
                    component={Link}
                    to={`/claims/${claim.claim_id}`}
                    sx={{ color: "info.main", fontWeight: 600 }}
                  >
                    {claim.claim_id}
                  </Box>
                </TableCell>
                <TableCell>{label(claim.claim_type)}</TableCell>
                <TableCell>{claim.summary}</TableCell>
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  {date(claim.submitted_on)}
                </TableCell>
                <TableCell align="right" sx={{ fontFamily: fontMono }}>
                  {money(claim.amount_claimed)}
                </TableCell>
                <TableCell>
                  <StateChip state={claim.state} />
                </TableCell>
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  {claim.decision && <DecisionChip decision={claim.decision} />}
                  {claim.decision === "approve" && claim.payout !== null && (
                    <Box component="span" sx={{ fontFamily: fontMono, ml: 1 }}>
                      {money(claim.payout)}
                    </Box>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </>
  );
}
