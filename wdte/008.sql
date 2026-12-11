UPDATE sources SET kind='trustpilot'
WHERE id='trustpilot' AND kind='manual' AND config='{}';

UPDATE opportunities SET provisional=1, validated_at=NULL,
  detail=json_set(detail,'$.provisional',json('true'),'$.independent_recurrence_reviewed',json('false'))
WHERE provisional=0 AND (
  id IN (SELECT id FROM problem_clusters WHERE origin='MOCK') OR
  NOT EXISTS (SELECT 1 FROM assessments a WHERE a.opportunity_id=opportunities.id
              AND a.criterion='recorrencia' AND a.points>0)
);
