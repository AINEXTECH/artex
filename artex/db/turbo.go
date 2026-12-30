package db

import (
	"database/sql"
	"errors"
	"fmt"
	"strconv"
)

// DecidedByTurbo is the actor class of a decision taken for a task in Turbo
// mode: the request was accepted automatically, no operator clicked. It is
// written by the two functions of this file only, never from a request.
const DecidedByTurbo = "turbo"

// ErrTurboNotApplied reports a request Turbo did not decide: its task is not in
// Turbo mode (or no longer is), the request belongs to no task, or it is one
// only an operator decides. The request is left exactly as it was.
var ErrTurboNotApplied = errors.New("turbo does not decide this request")

// turboReason is the decision reason recorded on a classic ask Turbo accepted.
const turboReason = "Turbo approved execution"

// turboTaskOf is the task whose Turbo mode decides an open row ip: its own task,
// or for a finding retest conversation the retested finding's source task.
const turboTaskOf = `COALESCE(NULLIF(ip.task_id,''), (SELECT f.task_id::text FROM finding_retests r
JOIN findings f ON f.id=r.finding_id WHERE r.conversation_id=ip.conversation_id ORDER BY r.id DESC LIMIT 1))`

// TurboCovers reports whether Turbo would decide the open request id right
// now: it belongs to a task in Turbo mode and is not marked human-only. It
// takes no lock and decides nothing; ResolveInterceptTurbo and
// ResolveTargetRequestTurbo check again under the lock of the task row. A
// caller reads it before doing work an automatic decision needs, such as the
// lookup of a name.
func (d *DB) TurboCovers(id int64) (bool, error) {
	var covers bool
	err := d.QueryRow(`SELECT t.turbo AND COALESCE(ip.audit->>'human_only','') <> 'true'
FROM intercept_pending ip JOIN tasks t ON t.id::text = `+turboTaskOf+` AND t.deleted_at IS NULL
WHERE ip.id=$1 AND ip.status='pending'`, id).Scan(&covers)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	return covers, err
}

// ResolveInterceptTurbo accepts the open classic ask id on behalf of Turbo and
// records it as decided by turbo, with no approver. The task of the row is
// locked first, as a switch of the mode locks it, so an acceptance never
// commits after the switch off did. ok is false when the row is not open; a row
// Turbo may not decide returns ErrTurboNotApplied and stays as it was.
func (d *DB) ResolveInterceptTurbo(id int64) (ok bool, err error) {
	tx, err := d.Begin()
	if err != nil {
		return false, err
	}
	defer tx.Rollback()
	var taskID sql.NullString
	err = tx.QueryRow(`SELECT `+turboTaskOf+` FROM intercept_pending ip
WHERE ip.id=$1 AND ip.status='pending' AND ip.target_key IS NULL`, id).Scan(&taskID)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if !taskID.Valid {
		return false, ErrTurboNotApplied
	}
	taskIDValue, err := strconv.ParseInt(taskID.String, 10, 64)
	if err != nil {
		return false, fmt.Errorf("approval request %d: task id %q: %w", id, taskID.String, err)
	}
	// Lock task before pending, matching task deletion's lock order.
	var turbo bool
	err = tx.QueryRow(`SELECT turbo FROM tasks WHERE id=$1 AND deleted_at IS NULL FOR UPDATE`, taskIDValue).Scan(&turbo)
	if errors.Is(err, sql.ErrNoRows) || (err == nil && !turbo) {
		return false, ErrTurboNotApplied
	}
	if err != nil {
		return false, err
	}
	var humanOnly bool
	err = tx.QueryRow(`SELECT COALESCE(audit->>'human_only','') = 'true' FROM intercept_pending
WHERE id=$1 AND status='pending' AND target_key IS NULL FOR UPDATE`, id).Scan(&humanOnly)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if humanOnly {
		return false, ErrTurboNotApplied
	}
	if ok, err = resolveIntercept(tx, id, "allowed", "allow", turboReason, DecidedByTurbo, "", ""); err != nil || !ok {
		return false, err
	}
	return true, tx.Commit()
}

// ResolveTargetRequestTurbo accepts the open target request id on behalf of
// Turbo, in the transaction a human approval uses: the displayed addresses (or
// resolved, for a request raised by name) are pinned for the task, and the row
// and the pin record turbo as the one who decided. A request Turbo may not
// decide returns ErrTurboNotApplied and stays open; a task whose target gate is
// off gets the system denial a human approval gets (ErrTargetGateDisabled).
func (d *DB) ResolveTargetRequestTurbo(id int64, resolved *TargetAddresses) (pin *TargetPin, ok bool, err error) {
	return d.resolveTargetRequest(id, true, decisionActor{class: DecidedByTurbo}, resolved)
}
