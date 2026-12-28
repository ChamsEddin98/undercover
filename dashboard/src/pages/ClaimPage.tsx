import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";
import { useState } from "react";
import { Link, useLoaderData, useRevalidator } from "react-router";
import type {
  Claim,
  ClaimState,
  Customer,
  Handler,
  Policy,
  Step,
} from "../api";
import { DecisionChip, Panel, StateChip } from "../components";
import { useLiveEvents } from "../live";
import { date, label, money } from "../format";
import { parseJson } from "../json";
import type { ClaimData } from "../loaders";
import { fontAccent, fontMono } from "../theme";
import { SignOff } from "./SignOff";
import { Steps } from "./Steps";

function Fact({ name, value }: Readonly<{ name: string; value: string }>) {
  return (
    <Box sx={{ mb: 1.5 }}>
      <Typography variant="body2" color="text.secondary">
        {name}
      </Typography>
      <Typography>{value}</Typography>
    </Box>
  );
}

const NO_DECISION: Partial<Record<ClaimState, string>> = {
  waiting: "The agent hasn't worked this claim yet.",
  in_progress: "The agent is working on this claim.",
  needs_handler:
    "The agent failed twice on this claim, so it is left for a handler.",
};

const DOCUMENT_NAMES: Record<string, string> = {
  wording: "Policy wording",
  manual: "Claims manual",
};

interface SectionRead {
  document: string;
  number: number;
  title: string;
}

/** The sections the agent read, from the results of its read_section calls. */
function sectionsRead(steps: Step[]): SectionRead[] {
  const read = new Map<string, SectionRead>();
  for (const step of steps) {
    if (step.kind !== "tool_result" || step.name !== "read_section") continue;
    const section = parseJson(step.content) as Partial<SectionRead> | undefined;
    if (section?.document && section.number && section.title) {
      read.set(`${section.document} ${String(section.number)}`, {
        document: section.document,
        number: section.number,
        title: section.title,
      });
    }
  }
  return [...read.values()];
}

function SectionsPanel({ steps }: Readonly<{ steps: Step[] }>) {
  const read = sectionsRead(steps);
  if (read.length === 0) return null;
  return (
    <Panel title="Sections read">
      <Box component="ul" aria-label="Sections read" sx={{ m: 0, pl: 2.5 }}>
        {read.map((section) => (
          <li key={`${section.document} ${String(section.number)}`}>
            <Typography variant="body2">
              {DOCUMENT_NAMES[section.document] ?? section.document},{" "}
              {section.number}. {section.title}
            </Typography>
          </li>
        ))}
      </Box>
    </Panel>
  );
}

function DecisionPanel({
  claim,
  handlers,
}: Readonly<{ claim: Claim; handlers: Handler[] }>) {
  if (!claim.decision) {
    return (
      <Panel title="Decision">
        <Typography color="text.secondary">
          {NO_DECISION[claim.state]}
        </Typography>
      </Panel>
    );
  }
  return (
    <Panel title="Decision">
      <Stack direction="row" sx={{ alignItems: "center", gap: 2, mb: 2 }}>
        <DecisionChip decision={claim.decision} />
        {claim.decision === "approve" && claim.payout !== null && (
          <Typography sx={{ fontFamily: fontMono, fontSize: "1.4rem" }}>
            {money(claim.payout)}
          </Typography>
        )}
      </Stack>
      <Typography sx={{ fontFamily: fontAccent, fontSize: "1.2rem", mb: 1 }}>
        {claim.reason}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        Policy section: {claim.policy_section}
      </Typography>
      {claim.state === "awaiting_signoff" && claim.payout !== null && (
        <SignOff payout={claim.payout} handlers={handlers} />
      )}
      {claim.payment && (
        <Typography sx={{ mt: 2 }}>
          Paid {money(claim.payment.amount)} on {date(claim.payment.paid_at)}
          {claim.payment.signed_off_by &&
            `, signed off by ${claim.payment.signed_off_by}`}
        </Typography>
      )}
    </Panel>
  );
}

function ItemsPanel({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <Panel title="Items claimed">
      <Table size="small" aria-label="Items claimed">
        <TableHead>
          <TableRow>
            <TableCell>Item</TableCell>
            <TableCell>Category</TableCell>
            <TableCell align="right">Amount</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {claim.items.map((item) => (
            <TableRow key={item.description}>
              <TableCell>{item.description}</TableCell>
              <TableCell>{label(item.category)}</TableCell>
              <TableCell align="right" sx={{ fontFamily: fontMono }}>
                {money(item.amount)}
              </TableCell>
            </TableRow>
          ))}
          <TableRow>
            <TableCell colSpan={2} sx={{ fontWeight: 600 }}>
              Total claimed
            </TableCell>
            <TableCell align="right" sx={{ fontFamily: fontMono }}>
              {money(claim.amount_claimed)}
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </Panel>
  );
}

function DocumentsPanel({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <Panel title="Documents">
      <Stack sx={{ gap: 2 }}>
        {claim.documents.map((document) => (
          <Box key={document.name}>
            <Typography variant="h3">{document.name}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>
              {label(document.type)}
            </Typography>
            <Typography variant="body2">{document.content}</Typography>
          </Box>
        ))}
      </Stack>
    </Panel>
  );
}

function PolicyPanel({ policy }: Readonly<{ policy: Policy }>) {
  const addOns = policy.add_on_details.map((addOn) => addOn.name).join(", ");
  return (
    <Panel title="Policy">
      <Fact name="Policy" value={policy.policy_id} />
      <Fact name="Plan" value={policy.plan_details.name} />
      <Fact name="Add-ons" value={addOns || "None"} />
      <Fact name="Purchased" value={date(policy.purchased_on)} />
      <Fact
        name="Trip"
        value={`${policy.trip.destination}, ${date(policy.trip.departs_on)} to ${date(policy.trip.returns_on)}`}
      />
      <Fact name="Trip cost" value={money(policy.trip.trip_cost)} />
      <Fact name="Travelers" value={policy.travelers.join(", ")} />
    </Panel>
  );
}

function CustomerPanel({ customer }: Readonly<{ customer: Customer }>) {
  return (
    <Panel title="Customer">
      <Fact name="Name" value={customer.name} />
      <Fact name="Customer since" value={date(customer.customer_since)} />
      <Typography variant="body2" color="text.secondary">
        Earlier claims
      </Typography>
      {customer.previous_claims.length === 0 && <Typography>None</Typography>}
      {customer.previous_claims.map((earlier) => (
        <Box key={earlier.claim_id} sx={{ mt: 1 }}>
          <Typography variant="body2" sx={{ fontFamily: fontMono }}>
            {earlier.claim_id}, {date(earlier.filed_on)}
          </Typography>
          <Typography variant="body2">
            {earlier.summary}. {label(earlier.outcome)}
            {earlier.amount_paid > 0 && `, ${money(earlier.amount_paid)}`}
          </Typography>
        </Box>
      ))}
    </Panel>
  );
}

/** Steps from live events that the loaded claim doesn't hold yet. */
function useLiveClaim(claim: Claim, loadedAt: number): Step[] {
  const revalidator = useRevalidator();
  const [newSteps, setNewSteps] = useState<Step[]>([]);
  useLiveEvents(loadedAt, {
    step_added: (step) => {
      if (step.claim_id === claim.claim_id) {
        setNewSteps((current) => [...current, step]);
      }
    },
    claim_updated: (row) => {
      if (row.claim_id === claim.claim_id) void revalidator.revalidate();
    },
    reload: () => {
      void revalidator.revalidate();
    },
  });
  const steps = new Map(claim.steps.map((step) => [step.step_id, step]));
  for (const step of newSteps) {
    if (step.claim_id === claim.claim_id) steps.set(step.step_id, step);
  }
  return [...steps.values()].sort((a, b) => a.step_id - b.step_id);
}

export function ClaimPage() {
  const { loadedAt, claim, policy, customer, handlers } =
    useLoaderData<ClaimData>();
  const steps = useLiveClaim(claim, loadedAt);
  return (
    <>
      <Box component={Link} to="/" sx={{ color: "info.main" }}>
        Back to the queue
      </Box>
      <Stack
        direction="row"
        sx={{ alignItems: "center", gap: 2, mt: 2, mb: 1, flexWrap: "wrap" }}
      >
        <Typography variant="h1" sx={{ fontFamily: fontMono }}>
          {claim.claim_id}
        </Typography>
        <StateChip state={claim.state} />
      </Stack>
      <Typography sx={{ mb: 3 }} color="text.secondary">
        {label(claim.claim_type)} in {claim.incident_location} on{" "}
        {date(claim.incident_date)}, submitted {date(claim.submitted_on)}
      </Typography>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: {
            xs: "minmax(0, 1fr)",
            md: "minmax(0, 2fr) minmax(0, 1fr)",
          },
          gap: 3,
          alignItems: "start",
        }}
      >
        <Stack sx={{ gap: 3 }}>
          <DecisionPanel claim={claim} handlers={handlers} />
          <Panel title="The customer's story">
            <Typography>{claim.story}</Typography>
          </Panel>
          <ItemsPanel claim={claim} />
          <DocumentsPanel claim={claim} />
        </Stack>
        <Stack sx={{ gap: 3 }}>
          <SectionsPanel steps={steps} />
          <Steps steps={steps} working={claim.state === "in_progress"} />
          <PolicyPanel policy={policy} />
          <CustomerPanel customer={customer} />
        </Stack>
      </Box>
    </>
  );
}
