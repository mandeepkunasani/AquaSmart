import { Navigate, Route } from "react-router-dom";

/** Convenience redirects for links used in notifications. */
export const aliases = [
  <Route key="a1" path="/services/enquiries" element={<Navigate to="/technician-support" replace />} />,
  <Route key="a2" path="/tech/requests/:id" element={<Navigate to="/tech/requests" replace />} />,
];
