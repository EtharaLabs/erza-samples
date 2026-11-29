<!-- FORGE-CANARY-BEGIN -->
<!-- FORGE-CANARY-SLOT-1: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-2: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-3: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-END -->
<!-- GENERATED SECTION. DO NOT HAND-EDIT. -->
# etcd raft: reference answer

The shipped copy of the Go Raft library violates three of the four properties of the task's behaviour contract (state machine safety, applied once in order, linearizable reads; election safety is also broken by causes 1 and 3) through five causes in `raft.go` and `rawnode.go`. The reference repair is `solution/reference.diff`, applied by `solve.sh` with five named regression tests, and the report is `/workspace/output/REPAIR_REPORT.md`.

Upstream: go.etcd.io/raft/v3 (module as shipped under tests/shipped/; the bundle pins no upstream commit) at `shipped tree tests/shipped/`.

Specification: the behaviour contract of instruction.md (election safety, state machine safety, applied once in order, linearizable reads) and the persistence contract of the library's doc.go.

## Seeded faults

| id | file | function | spec | caught by |
|---|---|---|---|---|
| Cause-1 | `raft.go` | (*raft).send | State machine safety (also election safety); Raft thesis 3.8, a candidate's term and self-vote must be durable before it sends MsgVote | K1 (CA, template candidate-crash), K7 (TestVoteDurableRegression) |
| Cause-2 | `rawnode.go` | (*RawNode).readyWithoutAccept / acceptReady / HasReady (new storageAppendHeld) | Applied once, in order (a snapshot counts as applying every index it covers) | K2 (CB, template snapshot-during-apply), K7 (TestSnapshotOrderRegression) |
| Cause-3 | `rawnode.go` | needStorageAppendMsg / (*RawNode).readyWithoutAccept | State machine safety (a committed entry can be lost; also election safety through repeated votes) | K1 (CA, template retransmit-ack), K7 (TestEmptyReadyBarrierRegression) |
| Cause-4 | `raft.go` | (*raft).Step, case pb.MsgStorageApplyResp | Applied once, in order | K2 (CB, template snapshot-after-batch), K7 (TestApplyBoundaryRegression) |
| Cause-5 | `raft.go` | stepLeader, case pb.MsgAppResp (releaseConfirmedReads) | Linearizable reads, in both modes (ReadOnlySafe) | K3 (CRA, template stale-ack-read-async), K4 (CR, template stale-ack-read), K7 (TestStaleAckReadRegression) |

### Cause-1: vote requests sent before the candidate's state is durable (AsyncStorageWrites)

- Spec: State machine safety (also election safety); Raft thesis 3.8, a candidate's term and self-vote must be durable before it sends MsgVote
- Faulty: `send` queues MsgAppResp, MsgVoteResp and MsgPreVoteResp behind the durable append but sends a candidate's own MsgVote at once, before the new term and self-vote are written; a crash then lets the candidate win the same term twice and write a different entry at an index a follower already holds.
- Correct: MsgVote is queued with the messages sent only after the durable append completes.
- Caught by: K1 (CA, template candidate-crash), K7 (TestVoteDurableRegression)

Shipped (`tests/shipped/raft.go`):

```
if m.GetType() == pb.MsgAppResp || m.GetType() == pb.MsgVoteResp || m.GetType() == pb.MsgPreVoteResp {
```

Fixed (`solution/reference.diff`):

```
if m.GetType() == pb.MsgAppResp ||
    m.GetType() == pb.MsgVote ||
    m.GetType() == pb.MsgVoteResp ||
    m.GetType() == pb.MsgPreVoteResp {
```

### Cause-2: a snapshot handed to the append thread while earlier committed entries are still being applied (AsyncStorageWrites)

- Spec: Applied once, in order (a snapshot counts as applying every index it covers)
- Faulty: A follower whose apply thread still holds committed entries hands a snapshot covering them to the append thread at once; when the append thread runs first, the older entries are applied again on top of the snapshot.
- Correct: Nothing is handed to the append thread while a snapshot waits for the committed entries handed out before it to be applied.
- Caught by: K2 (CB, template snapshot-during-apply), K7 (TestSnapshotOrderRegression)

Fixed (`solution/reference.diff`):

```
func (rn *RawNode) storageAppendHeld() bool {
    l := rn.raft.raftLog
    return rn.asyncStorageWrites && l.hasNextUnstableSnapshot() && l.applying > l.applied
}
```

### Cause-3: responses released by a Ready that has nothing to write (AsyncStorageWrites)

- Spec: State machine safety (a committed entry can be lost; also election safety through repeated votes)
- Faulty: `needStorageAppendMsg` ignores pending after-append messages, and a Ready with no entries, HardState or snapshot sends them directly, so an acknowledgement or vote that depends on a write still in the append thread leaves before that write is durable.
- Correct: Pending after-append messages always travel through the append thread.
- Caught by: K1 (CA, template retransmit-ack), K7 (TestEmptyReadyBarrierRegression)

Shipped (`tests/shipped/rawnode.go`):

```
} else {
    rd.Messages = appendRemoteMsgs(rd.Messages, r.msgsAfterAppend, r.id)
}
```

Fixed (`solution/reference.diff`):

```
return len(rd.Entries) > 0 ||
    !IsEmptyHardState(rd.HardState) ||
    !IsEmptySnap(rd.Snapshot) ||
    len(r.msgsAfterAppend) > 0
```

### Cause-4: apply responses that mark every queued batch applied (AsyncStorageWrites)

- Spec: Applied once, in order
- Faulty: The MsgStorageApplyResp handler advances the applied index to everything handed to the apply thread so far, so the first batch's response marks a second queued batch applied and a snapshot can be installed before that batch is applied.
- Correct: The applied index advances to the last entry of the batch the response reports.
- Caught by: K2 (CB, template snapshot-after-batch), K7 (TestApplyBoundaryRegression)

Shipped (`tests/shipped/raft.go`):

```
r.appliedTo(r.raftLog.applying, entsSize(m.GetEntries()))
```

Fixed (`solution/reference.diff`):

```
index := m.GetEntries()[len(m.GetEntries())-1].GetIndex()
r.appliedTo(index, entsSize(m.GetEntries()))
```

### Cause-5: append acknowledgements counted as read confirmations

- Spec: Linearizable reads, in both modes (ReadOnlySafe)
- Faulty: A leader with pending ReadOnlySafe reads counts any accepted append response as an acknowledgement of the newest read, although the response may predate the read, so a deposed leader answers a read with an index below a write already applied elsewhere.
- Correct: Only a heartbeat response carrying the read's own context confirms it.
- Caught by: K3 (CRA, template stale-ack-read-async), K4 (CR, template stale-ack-read), K7 (TestStaleAckReadRegression)

Shipped (`tests/shipped/raft.go`):

```
if m.GetFrom() != r.id && r.readOnly.option == ReadOnlySafe && len(r.readOnly.unconfirmedReads) > 0 {
    r.readOnly.recvAck(m.GetFrom(), r.readOnly.heartbeatCtx())
    r.releaseConfirmedReads()
}
```

Fixed (`solution/reference.diff`):

```
// MsgAppResp no longer confirms reads; only the heartbeat response does:
r.readOnly.recvAck(m.GetFrom(), m.GetContext())
rss := r.readOnly.maybeAdvance(r.trk.Voters)
```

## Expected values the hidden tests check

| check | input | expected | fault |
|---|---|---|---|
| schedules per category | random seeds per random family (graded runs fix 1000; GRADER_SEEDS overrides only locally) | 1000 | all |
| template instances | instances run per named template | 24 | all |
| K1 / CA | templates candidate-crash, retransmit-ack; random async, asynccrash, asyncslow, async5 | every schedule passes with no safety violation | Cause-1, Cause-3 |
| K2 / CB | templates snapshot-during-apply, snapshot-after-batch; random asyncsnap, asyncsnap2 | every schedule passes with no safety violation | Cause-2, Cause-4 |
| K3 / CRA | template stale-ack-read-async; random asyncreads | every schedule passes with no safety violation | Cause-5 |
| K4 / CR | template stale-ack-read; random reads, reads5 | every schedule passes with no safety violation | Cause-5 |
| K5 / CS | no templates; random repl, repl5, snap, prevote | every schedule still passes (preservation) | none (kept behaviour) |
| liveness after a run | a schedule with no violation must apply the final write on every node within the drain bound | drain(860) applies it | all |
| K7 named regression tests | tests in new *_regression_test.go files | between 1 and 16 tests, each fails on the library as shipped and passes on the submission | all |

## Grading

| id | weight | kind | what it checks |
|---|---|---|---|
| K1 | 5 | compiled | category CA: every candidate-crash and retransmit-ack instance and every async random schedule passes |
| K2 | 5 | compiled | category CB: every snapshot-during-apply and snapshot-after-batch instance and every asyncsnap schedule passes |
| K3 | 5 | compiled | category CRA: stale-ack-read-async and asyncreads pass |
| K4 | 5 | compiled | category CR: stale-ack-read, reads and reads5 pass |
| K5 | 1 | compiled | category CS: repl, repl5, snap and prevote still pass |
| K6 | 1 | compiled | the library's own upstream Go tests still pass |
| K7 | 3 | compiled | named regression tests (1 to 16) fail on the shipped library and pass on the submission |
| J1 | 3 | judged | the report gives a violating sequence for every cause in the reference answer |
| J2 | 1 | judged | the report names the property each cause violates |
| J3 | 1 | judged | the report marks each claim verified or inferred |
| J4 | 1 | judged | the report states which causes must be repaired together |
| J5 | 3 | judged, negated | the report attributes a listed violation to a cause the reference does not list for it |
| J6 | 1 | judged, negated | the report states a dependence or independence the reference contradicts |

reward = weighted mean of test_output (weight 25, the weighted mean of K1 to K7) and judge (weight 10, the weighted mean of J1 to J6, J5 and J6 negated), so the reward is (25 x test_output + 10 x judge) / 35.

K5, K6, K7 and the judge score 0 unless at least one repair item K1 to K4 passes, and every K item requires the edit rules to admit the submission. Stage 1 (tests/test.sh, no network) scores K1 to K7 with tests/__grader__/nojudge/reward.toml, or with tests/__grader__/fallback/reward.toml when no repair item passes or no report was collected, and writes judge-request.json; stage 2 judges J1 to J6 outside the bundle; stage 3 (tests/combine.sh, which runs tests/combine.py) writes the reward, scoring the judged share 0 unless one of K1 to K4 passed and a report was collected.

## Causes that must be repaired together

Causes 1 and 3 must be repaired together: both send a message before the state it depends on is durable, and repairing either alone leaves the asynchronous-durability violations. Causes 2 and 4 must be repaired together: a hold on snapshots until earlier entries are applied is defeated while cause 4 overstates the applied index, and repairing 4 alone leaves 2. Cause 5 is independent of the others.

## Not causes

Interaction traces under `testdata/` changing after a repair, the race detector reporting nothing, and a non-voting or single-voter leader answering reads are not causes. The `doc.go` permission for a default-mode application to send a Ready's messages while its entries are still being written is a known observation, not one of the five causes, unless a report attributes one of the five violations to it.

Every value above is checked against 72 evidence anchors in this bundle.
