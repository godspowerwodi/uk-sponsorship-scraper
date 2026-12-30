-- Oracle sites to start with. Run after 1-migration.sql.
-- Legal name verified verbatim against the UK Home Office Register of Licensed Sponsors.
insert into public.scraper_sources (slug, source_kind, legal_name, notes, is_active)
select v.slug, 'oracle', v.legal_name, v.notes, true
from (values
  ('fa-eqid-saasfaprod1.fa.ocs.oraclecloud.com|CX_1', 'marks and spencer group plc', 'Marks & Spencer')
) as v(slug, legal_name, notes)
where not exists (
  select 1 from public.scraper_sources s where s.slug = v.slug and s.source_kind = 'oracle'
);

-- Teamtailor companies you already know: slug is the first part of <slug>.teamtailor.com.
-- insert into public.scraper_sources (slug, source_kind, legal_name, notes, is_active)
-- values ('example', 'teamtailor', 'example limited', 'Example', true);
