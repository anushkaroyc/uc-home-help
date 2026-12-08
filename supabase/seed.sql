begin;
insert into public.societies (id, name, pincode, locality, is_demo)
values ('1188fcd2-8a03-4595-8640-86b176113a53','Demo Residency','560102','HSR Layout, Bengaluru',true)
on conflict (id) do nothing;
insert into public.vouches (society_id, category_key, source, session_id)
select '1188fcd2-8a03-4595-8640-86b176113a53', counts.category_key, 'sample',
       'sample-' || counts.category_key || '-' || number
from (values ('cleaning',21), ('plumbing',9), ('electrical',7), ('ac_appliance',12),
      ('pest_control',6), ('salon_women',14), ('salon_men',5), ('spa_massage',4),
      ('carpentry',3), ('painting',2), ('water_purifier',4)) counts(category_key, n)
cross join lateral generate_series(1, counts.n) number
on conflict (session_id, society_id, category_key, source) do nothing;
commit;
