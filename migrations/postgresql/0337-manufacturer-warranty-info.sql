BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.manufacturers
    ADD COLUMN IF NOT EXISTS warranty_years integer,
    ADD COLUMN IF NOT EXISTS warranty_info text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS notes text NOT NULL DEFAULT '';

UPDATE public.manufacturers
SET warranty_years = 5
WHERE warranty_years IS NULL
  AND (
      name ILIKE '%宁德时代%' OR name ILIKE '%阳光%' OR name ILIKE '%比亚迪%'
      OR name_en ILIKE '%CATL%' OR name_en ILIKE '%Sungrow%' OR name_en ILIKE '%BYD%'
  );

UPDATE public.manufacturers
SET warranty_info = 'Qiu Huaming'
WHERE warranty_info = ''
  AND (name ILIKE '%宁德时代%' OR name_en ILIKE '%CATL%');

COMMIT;
