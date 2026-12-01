import type { RouteObject } from "react-router";
import { ErrorPage, Layout, Loading } from "./Layout";
import {
  claimLoader,
  instructionsLoader,
  queueLoader,
  signOffAction,
} from "./loaders";
import { ClaimPage } from "./pages/ClaimPage";
import { InstructionsPage } from "./pages/InstructionsPage";
import { QueuePage } from "./pages/QueuePage";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    errorElement: <ErrorPage />,
    hydrateFallbackElement: <Loading />,
    children: [
      { index: true, element: <QueuePage />, loader: queueLoader },
      {
        path: "claims/:claimId",
        element: <ClaimPage />,
        loader: claimLoader,
        action: signOffAction,
      },
      {
        path: "instructions",
        element: <InstructionsPage />,
        loader: instructionsLoader,
      },
    ],
  },
];
