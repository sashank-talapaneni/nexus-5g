import { useEffect } from "react";
import { LiveConnection } from "./connection";

/** Mount once (in Layout). Owns the WebSocket for the whole app. */
export function useLiveConnection(): void {
  useEffect(() => {
    const conn = new LiveConnection();
    void conn.start();
    return () => conn.stop();
  }, []);
}
