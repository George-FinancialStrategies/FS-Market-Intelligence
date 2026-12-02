import { useState } from "react";
import { Approvals } from "./Approvals";
import { FundNavs } from "./FundNavs";
import { MasterImport } from "./MasterImport";
import { ReviewQueue } from "./ReviewQueue";
import { WatchlistImport } from "./WatchlistImport";

/** Import and export of watchlists and the investment master, plus the import review queue. */
export default function DataView() {
  const [reviewVersion, setReviewVersion] = useState(0);
  const bump = () => setReviewVersion((v) => v + 1);
  return (
    <div className="data-view">
      <WatchlistImport />
      <MasterImport onChanged={bump} />
      <Approvals />
      <FundNavs />
      <ReviewQueue version={reviewVersion} onChanged={bump} />
    </div>
  );
}
