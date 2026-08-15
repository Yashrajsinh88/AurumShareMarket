export interface SequenceGuard {
  accept(sequence: number): boolean;
  reset(): void;
}

export function createSequenceGuard(): SequenceGuard {
  let latest = -1;
  return {
    accept(sequence: number) {
      if (!Number.isSafeInteger(sequence) || sequence < 0 || sequence <= latest) return false;
      latest = sequence;
      return true;
    },
    reset() {
      latest = -1;
    },
  };
}
