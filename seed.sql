-- 全部账号与业务记录均为课程演示数据，演示密码均为 Demo2027!
INSERT INTO users VALUES
  (1,'elder','陈秀兰','elder','5db7aa9bee4b58660e88d45ea008c8df','486faeb0838c45395db052f65f299b6091fba19befe797eaa538914bd32ea554'),
  (2,'admin','林岚','admin','b2b685f4a3a7183082271101db15a77d','bec11518c3da857de4eafbc23ab2222aa3bdfb31716879ae44544b449388b5f4'),
  (3,'worker','周敏','worker','e75b1c0d4b87af6252d9dcc9c8ada8f1','a85b175400bb0e25e0e14ac4212831cd11a5ce911a0248080e8b90a360f8827a'),
  (4,'worker2','许乐','worker','81db0a9e44cb94014e62fc1f4fa287e4','f8202d8482fb948f14336b785142654a22db89fac9de15023fa2e5e1c0cc87f0'),
  (5,'family','陈宁','family','e8fb2a1999cdbe44cb55f1b99c54f5e1','5f009cddb6095210e14e7a7fe91cd773fe19a7316f3cce3b634dc08944d7d202'),
  (6,'elder2','吴启明','elder','0b2853984ca9a7424d7cc06a9d8b4438','a054547cb8afb24e95eb83670b2e37dfb6bae006d261296831d839f8fab1bf2e'),
  (7,'family2','吴安','family','2671616f3edc14be4b864277bf958bfe','05718308c3360aa8d6009f92d4b71c8e220fc72ad54c204867b20be087d78272');

INSERT INTO user_profiles(user_id, phone, email, gender, age) VALUES
  (1,'13800138001','','女',72),
  (2,'0591-88009090','linlan@changqing.community','女',36),
  (3,'13800138003','','女',42),
  (4,'13800138004','','男',38),
  (5,'13800138005','chenning@example.com','男',45),
  (6,'13800138006','','男',74),
  (7,'13800138007','wuan@example.com','女',46);

INSERT INTO worker_profiles(user_id, gender, skills, certificate_info, cert_valid_until, zone, max_daily_orders) VALUES
  (3,'女','居家助洁,生活代办,关爱探访,适老检查,数字协助,助餐配送,通用','初级养老护理员证、社区居家照护上岗证','2028-12-31','长青片区',6),
  (4,'男','维修,居家助洁,生活代办,理发,适老检查,通用','低压电工操作证、家居便民维修上岗证','2028-06-30','银杏片区',6);

INSERT INTO elders(id, user_id, name, address, zone) VALUES
  (1,1,'陈阿姨','长青社区长青楼 2 单元 301','长青片区'),
  (2,6,'吴叔叔','长青社区银杏楼 1 单元 202','银杏片区'),
  (3,NULL,'陈叔叔','长青社区长青楼 1 单元 102','长青片区');

INSERT INTO elder_profiles(elder_id, full_name, gender, age, phone) VALUES
  (1,'陈秀兰','女',72,'13800138001'),
  (2,'吴启明','男',74,'13800138006'),
  (3,'陈建华','男',75,'13800138008');

INSERT INTO elder_profile_details(elder_id, identity_number, former_employer, marital_status, children_location, health_status, notes) VALUES
  (1,'350102195408120024','长青社区纺织厂','已婚','本市城区','日常生活可自理，外出时使用手杖。','上门前请先电话联系。'),
  (2,'350102195205190019','银杏社区物资站','已婚','邻市','可独立完成日常活动，久站容易疲劳。','家属通常周末探望。'),
  (3,'350102195103040015','长青社区机械厂','已婚','本市城区','可独立行走，上下楼时需要扶栏杆。','未开通个人账号，由子女代办。');

INSERT INTO elder_visit_brief(elder_id, access_info, mobility_level, communication_pref, preferred_worker_gender, safety_risks, preferred_worker_id, handover_note) VALUES
  (1,'长青楼2单元有电梯；门铃在门右侧，按铃后请稍等30秒','室内可独立行走，外出需手杖','普通话清晰，说话略慢即可','女','玄关地垫偏滑，进门请穿防滑鞋套；无宠物',3,'习惯上午服务，常用物品放客厅矮柜第二层，不要随意挪动药盒位置。'),
  (2,'银杏楼1单元步梯2楼，楼道灯声控；入户前电话告知','可自理，不宜久站或弯腰','声音需稍大，左耳听力略弱','','厨房地面偶有水渍；无宠物',4,'床头插座较松动，上次更换灯泡时已提醒注意用电安全。'),
  (3,'长青楼1单元1楼，单元门需物业值班室远程开锁','步态较慢，上下台阶需搀扶','福州话/普通话均可，需放慢语速','','家有小型泰迪犬，进门前请先提醒老人牵好',3,'午休12:30-14:00请勿打扰，优先安排上午或15:00后上门。');

INSERT INTO elder_access(user_id, elder_id, relationship, consent_status, can_book, can_view_health) VALUES
  (5,1,'子女','active',1,1),
  (5,3,'子女','pending_verify',1,1),
  (7,2,'子女','active',1,1);

INSERT INTO recurring_plans(id, elder_id, creator_id, service_id, weekdays, hour, start_date, end_date, note, status) VALUES
  (1,1,5,12,'1,4','11:00',date('now','+1 days'),date('now','+28 days'),'少油少盐，午餐送至门口核对份数。','active');

INSERT INTO orders(id,elder_id,requester_id,requester_role,service_id,slot,note,status,worker_id,created_at,updated_at,source_channel,priority,visit_code,confirmed_by_role) VALUES
  (1,1,5,'family',1,date('now','+2 days')||'T10:00','主要清洁客厅与厨房台面。','pending',NULL,'2026-12-12T02:00:00Z','2026-12-12T02:00:00Z','family_web','normal','',''),
  (2,3,5,'family',3,date('now','+3 days')||'T14:00','近两周未上门探访，请重点关注居家安全。','approved',NULL,'2026-12-12T02:20:00Z','2026-12-12T03:00:00Z','family_web','high','',''),
  (3,1,1,'elder',2,date('now','+4 days')||'T09:00','代领社区冬季体检通知单并送到家里。','assigned',3,'2026-12-12T01:00:00Z','2026-12-12T02:00:00Z','elder_web','normal','482916',''),
  (4,1,5,'family',3,'2026-12-10T10:00','常规关爱探访。','closed',3,'2026-12-08T02:00:00Z','2026-12-10T05:00:00Z','family_web','normal','','elder'),
  (5,2,6,'elder',5,date('now','+2 days')||'T14:00','床头灯闪烁不亮，已备好替换灯泡。','pending',NULL,'2026-12-12T06:00:00Z','2026-12-12T06:00:00Z','elder_web','high','',''),
  (6,1,1,'elder',16,date('now','+2 days')||'T15:00','希望朗读近期本地报刊。','accepted',3,'2026-12-12T07:00:00Z','2026-12-12T08:00:00Z','elder_web','normal','639412','');

INSERT INTO order_deliverables(order_id, title, status, note) VALUES
  (1,'客厅与厨房台面擦拭','pending',''),
  (1,'地面扫拖与垃圾归置','pending',''),
  (1,'常用物品表面整理','pending',''),
  (2,'入户陪伴交流与近况记录','pending',''),
  (2,'水电燃气基础安全巡视','pending',''),
  (3,'社区材料代领/代交','pending',''),
  (3,'物品当面核对交接','pending',''),
  (4,'入户陪伴交流与近况记录','done','已完成交流'),
  (4,'水电燃气基础安全巡视','done','水电正常'),
  (5,'开关面板与灯头检测','pending',''),
  (5,'更换家用吸顶灯/床头灯/灯泡','pending',''),
  (5,'通电安全测试','pending',''),
  (6,'大声清晰朗读报刊/图书','pending',''),
  (6,'陪聊交流并记录阅读偏好','pending','');

INSERT INTO visits(order_id, worker_id, outcome, detail, pending_items, recorded_at) VALUES
  (4,3,'completed','按约完成关爱探访，已与老人及家属确认服务事项。','','2026-12-10T04:00:00Z');

INSERT INTO order_events(order_id,actor_id,action,old_status,new_status,note,happened_at) VALUES
  (1,5,'create',NULL,'pending','','2026-12-12T02:00:00Z'),
  (2,5,'create',NULL,'pending','','2026-12-12T02:20:00Z'),
  (2,2,'approve','pending','approved','','2026-12-12T03:00:00Z'),
  (3,1,'create',NULL,'pending','','2026-12-12T01:00:00Z'),
  (3,2,'approve','pending','approved','','2026-12-12T01:30:00Z'),
  (3,2,'assign','approved','assigned','','2026-12-12T02:00:00Z'),
  (4,5,'create',NULL,'pending','','2026-12-08T02:00:00Z'),
  (4,2,'approve','pending','approved','','2026-12-08T03:00:00Z'),
  (4,2,'assign','approved','assigned','','2026-12-08T04:00:00Z'),
  (4,3,'accept','assigned','accepted','','2026-12-08T05:00:00Z'),
  (4,3,'visit','accepted','submitted','','2026-12-10T04:00:00Z'),
  (4,1,'confirm','submitted','closed','','2026-12-10T05:00:00Z'),
  (5,6,'create',NULL,'pending','','2026-12-12T06:00:00Z'),
  (6,1,'create',NULL,'pending','','2026-12-12T07:00:00Z'),
  (6,2,'approve','pending','approved','','2026-12-12T07:20:00Z'),
  (6,2,'assign','approved','assigned','','2026-12-12T07:40:00Z'),
  (6,3,'accept','assigned','accepted','','2026-12-12T08:00:00Z');
