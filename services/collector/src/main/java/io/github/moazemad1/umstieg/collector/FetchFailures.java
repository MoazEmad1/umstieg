package io.github.moazemad1.umstieg.collector;

public class FetchFailures {

    public enum Transition { NONE, FAILING, RECOVERED }

    private final int alertAfter;
    private int inARow;
    private boolean failing;

    public FetchFailures(int alertAfter) {
        this.alertAfter = alertAfter;
    }

    public synchronized Transition record(boolean failed) {
        if (!failed) {
            inARow = 0;
            if (failing) {
                failing = false;
                return Transition.RECOVERED;
            }
            return Transition.NONE;
        }
        inARow++;
        if (!failing && inARow >= alertAfter) {
            failing = true;
            return Transition.FAILING;
        }
        return Transition.NONE;
    }

    public synchronized int inARow() {
        return inARow;
    }
}
