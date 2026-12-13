import React, { useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { clearAuthSession } from "@/features/auth/storage";
import { OpsConsole } from "@/features/ops-console/OpsConsole";

export const OperatorPage: React.FC = () => {
  const navigate = useNavigate();
  const signOut = useCallback(
    (state?: { from: string }) => {
      clearAuthSession();
      navigate("/login", { replace: true, ...(state ? { state } : {}) });
    },
    [navigate],
  );
  const switchAccount = useCallback(() => signOut(), [signOut]);
  const unauthorized = useCallback(() => signOut({ from: "/operator" }), [signOut]);
  return <OpsConsole onSwitchAccount={switchAccount} onUnauthorized={unauthorized} />;
};
