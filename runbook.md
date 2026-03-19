# Incident Response Runbook

## Severity Classification

### Critical (P1)
- Payment processing errors > 10%
- Payment latency p99 > 5000ms
- Database unavailable or CPU > 90%
- Customer-facing service down
- Multiple critical alerts within 5 minutes

**Escalation**: Page on-call engineer immediately. Notify VP Engineering.

### High (P2)
- Error rate between 5-10%
- Latency p99 between 2000-5000ms
- Database CPU between 75-90%
- Single service degraded
- Performance impact on non-critical services

**Escalation**: Page on-call engineer. Notify team lead.

### Medium (P3)
- Error rate between 1-5%
- Performance degradation but within SLA
- Resource warning thresholds
- Non-critical service issues

**Escalation**: Post in #incidents channel. Can handle during business hours.

---

## Payment Processor (HIGH-CRITICALITY SERVICE)

### Known Issues & Fixes

#### Issue: Query Performance Regression in v2.4.1
**Affected**: Payment transaction validation queries
**Root Cause**: Query planner changes in v2.4.1 causing full table scans instead of index usage
**Symptoms**:
- Database latency spike (>1000ms per query)
- CPU utilization >80%
- Connection pool exhaustion
- Payment error rate >10%

**Remediation**:
1. Rollback to v2.3.8 (automated via circuit breaker)
2. Block v2.4.1 from production
3. Contact backend team for optimization of payment validation queries
4. Re-test v2.4.1 with optimized queries before next deployment

**Estimated Recovery Time**: 2-5 minutes (automatic rollback)

---

## Database Primary Node (HIGH-CRITICALITY SERVICE)

### Connection Pool Management
- **Max Connections**: 250
- **Warning Threshold**: 200 connections (80%)
- **Critical Threshold**: 245 connections (98%)
- **Action**: Kill idle connections or scale horizontally

### CPU Pressure Response
- **75%**: Enable query result caching, reduce batch sizes
- **85%**: Enable connection pooling limits, route to replicas
- **95%**: Declare incident, page on-call DBA, prepare failover

### Slow Query Investigation
- Check logs: `database-primary.log`
- Identify queries taking >1000ms
- Analyze query plan: may indicate missing indexes or query regression

---

## API Gateway (MEDIUM-CRITICALITY SERVICE)

### Queue Depth Thresholds
- **Normal**: < 10 items
- **Warning**: 10-50 items
- **Critical**: > 50 items

### Circuit Breaker Rules
- If downstream service returns 502 for >5 consecutive requests, mark unhealthy
- Route traffic to backup replica if available
- Resume routing when service responds healthy for >10 consecutive requests

### Load Shedding
- When queue depth > 100, start rejecting new requests with 429 Too Many Requests
- Prioritize authenticated payment requests over other traffic

---

## Cache Layer (Redis)

### Eviction Rate Thresholds
- **Normal**: < 5%
- **Warning**: 5-20%
- **Critical**: > 30%

### Actions
- If eviction rate > 30%: scale Redis cluster or increase max memory
- Monitor memory pressure on database (may indicate cache inefficiency)

---

## Incident Response Flow

1. **Detection**: Automated alerts trigger for critical metrics
2. **Triage**: Determine severity and impacted services
3. **Investigation**: Analyze logs, metrics, chat for root cause
4. **Hypothesis**: Generate 2-3 possible root causes
5. **Mitigation**: Implement quick fix (rollback, restart, etc.)
6. **Verification**: Confirm metrics normalize and incident is resolved
7. **Post-Mortem**: Document findings and prevent recurrence

---

## Service Ownership

- **payment-processor**: @backend-team (primary), @devops-team (deployments)
- **database-primary**: @dba-team (primary), @backend-team (queries)
- **api-gateway**: @platform-team
- **cache-layer**: @platform-team
- **notification-service**: @communications-team

---

## Escalation Contacts

- **On-Call Engineer**: Check PagerDuty rotation
- **VP Engineering**: notifications@company.com
- **Team Lead**: team-leads@company.com
- **Incident Commander**: incident@company.com
