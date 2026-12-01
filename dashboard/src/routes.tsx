import type { RouteObject } from "react-router";
import { ErrorPage, Layout } from "./Layout";
import { claimLoader, instructionsLoader, queueLoader } from "./loaders";
import { ClaimPage } from "./pages/ClaimPage";
import { InstructionsPage } from "./pages/InstructionsPage";
import { QueuePage } from "./pages/QueuePage";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    errorElement: <ErrorPage />,
    children: [
      { index: true, element: <QueuePage />, loader: queueLoader },
      {
        path: "claims/:claimId",
        element: <ClaimPage />,
        loader: claimLoader,
      },
      {
        path: "instructions",
        element: <InstructionsPage />,
        loader: instructionsLoader,
      },
    ],
  },
];
