import { useWorkspace } from "../../state/workspace";
import { ChartPanel } from "./ChartPanel";

export function ChartGrid() {
  const { state } = useWorkspace();
  return (
    <div className={`grid grid-${state.layoutCount}`} data-testid="chart-grid" data-layout={state.layoutCount}>
      {Array.from({ length: state.layoutCount }, (_, i) => <ChartPanel key={i} index={i} />)}
    </div>
  );
}
