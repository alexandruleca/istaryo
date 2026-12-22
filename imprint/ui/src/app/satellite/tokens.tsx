// Tokens in the phone and tablet app (T-c4ew3): the desktop's Tokens tab on
// the paired devices' live reports, through the data seam (ADR 0556). Ranyar
// runs no agents, so its view folds its paired devices' `tokens` as a
// desktop's server folds its peers' (ADR 0569): every device's last known
// days, and the rate of those reporting now. A device whose release sends no
// token use is listed as having no token numbers yet.
import type { Api, LocalApi } from "@/lib/data-source";
import { tokensFromPeers } from "@/components/agents/tokens/data";
import { TokensView } from "@/components/agents/tokens/view";
import type { Peer } from "./agents";
import { PhoneSource, readView } from "./local";
import { SatellitePage } from "./frame";

const TOKENS = "Tokens your agents used on your paired devices: today, the last 7 and 30 days by client, device and model, and their output per second right now.";

/** The desktop tab's reader, answered from read/live. An older host may answer a view it lacks with an object: no devices then. */
const getTokens: Api["getTokens"] = async () => {
  const peers = await readView<Peer[]>("live");
  return tokensFromPeers(Array.isArray(peers) ? peers : [], Date.now() / 1000);
};
const TOKENS_API: LocalApi = { getTokens };

export function Tokens() {
  return <SatellitePage title="Tokens" description={TOKENS} width="medium">
    <PhoneSource api={TOKENS_API}>
      {/* The frame pads the page; the desktop view pads only the Agents page. */}
      <TokensView className="" />
    </PhoneSource>
  </SatellitePage>;
}
