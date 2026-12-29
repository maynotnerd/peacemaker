INSERT INTO users(phone,full_name,role) VALUES ('79990000001','Специалист','specialist');
CREATE TABLE countries (code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL);
INSERT INTO countries VALUES ('AZ','Азербайджан'),('TJ','Таджикистан'),('UZ','Узбекистан'),
 ('MD','Молдова'),('UA','Украина'),('OTHER','Другая страна');
-- Каждое правило содержит варианты условий. Достаточно совпадения одного варианта.
INSERT INTO routes(code,name,conditions,next_action,deadline,priority) VALUES
 ('4.2','Трудовой договор или договор гражданско-правового характера',
 '[{"is_highly_qualified":[true]},{"is_specialist_family_member":[true]}]',
 'Трудоустроиться по трудовому договору или договору гражданско-правового характера.',
 'В течение 2 месяцев со дня въезда в РФ.',1),
 ('4.1','Трудоустройство с оформлением патента',
 '[{"citizenship":["AZ","TJ","UZ","MD","UA"],"is_highly_qualified":[false],"is_resettlement_participant":[false]}]',
 'Подготовить документы и подать заявление на патент.',
 'Подать заявление в течение 30 дней со дня въезда в РФ.',2);
