-- 全部账号与业务记录均为课程演示数据。
INSERT INTO users VALUES(1,'resident','陈宁','resident','5db7aa9bee4b58660e88d45ea008c8df','486faeb0838c45395db052f65f299b6091fba19befe797eaa538914bd32ea554');
INSERT INTO users VALUES(2,'admin','林岚','admin','b2b685f4a3a7183082271101db15a77d','bec11518c3da857de4eafbc23ab2222aa3bdfb31716879ae44544b449388b5f4');
INSERT INTO users VALUES(3,'worker','周敏','worker','e75b1c0d4b87af6252d9dcc9c8ada8f1','a85b175400bb0e25e0e14ac4212831cd11a5ce911a0248080e8b90a360f8827a');
INSERT INTO users VALUES(4,'worker2','许乐','worker','81db0a9e44cb94014e62fc1f4fa287e4','f8202d8482fb948f14336b785142654a22db89fac9de15023fa2e5e1c0cc87f0');
INSERT INTO users VALUES(5,'resident2','吴安','resident','e8fb2a1999cdbe44cb55f1b99c54f5e1','5f009cddb6095210e14e7a7fe91cd773fe19a7316f3cce3b634dc08944d7d202');
INSERT INTO elders VALUES
  (1,'陈阿姨','长青社区长青楼 2 单元 301'),
  (2,'吴叔叔','长青社区银杏楼 1 单元 202'),
  (3,'陈叔叔','长青社区长青楼 1 单元 102');
INSERT INTO elder_access VALUES (1,1,'家属'),(1,3,'家属'),(5,2,'家属');
INSERT INTO services VALUES
  (1,'居家助洁','基础整理和地面清洁'),
  (2,'生活代办','代为办理社区日常事务'),
  (3,'关爱探访','在约定时段提供非医疗探访');
INSERT INTO orders(id,elder_id,requester_id,service_id,slot,status,worker_id,created_at,updated_at) VALUES
  (1,1,1,1,date('now','+2 days')||'T10:00','pending',NULL, '2026-12-12T02:00:00Z','2026-12-12T02:00:00Z'),
  (2,3,1,3,date('now','+3 days')||'T14:00','approved',NULL,'2026-12-12T02:20:00Z','2026-12-12T03:00:00Z'),
  (3,1,1,2,date('now','+4 days')||'T09:00','assigned',3,'2026-12-12T01:00:00Z','2026-12-12T02:00:00Z'),
  (4,1,1,3,'2026-12-10T10:00','closed',3,'2026-12-08T02:00:00Z','2026-12-10T05:00:00Z'),
  (5,2,5,1,date('now','+2 days')||'T14:00','pending',NULL,'2026-12-12T06:00:00Z','2026-12-12T06:00:00Z');
INSERT INTO visits VALUES (4,3,'completed','按约完成关爱探访，已与家属确认服务事项。','2026-12-10T04:00:00Z');
INSERT INTO order_events(order_id,actor_id,action,old_status,new_status,note,happened_at) VALUES
  (1,1,'create',NULL,'pending','','2026-12-12T02:00:00Z'),
  (2,1,'create',NULL,'pending','','2026-12-12T02:20:00Z'),
  (2,2,'approve','pending','approved','','2026-12-12T03:00:00Z'),
  (3,1,'create',NULL,'pending','','2026-12-12T01:00:00Z'),
  (3,2,'approve','pending','approved','','2026-12-12T01:30:00Z'),
  (3,2,'assign','approved','assigned','','2026-12-12T02:00:00Z'),
  (4,1,'create',NULL,'pending','','2026-12-08T02:00:00Z'),
  (4,2,'approve','pending','approved','','2026-12-08T03:00:00Z'),
  (4,2,'assign','approved','assigned','','2026-12-08T04:00:00Z'),
  (4,3,'accept','assigned','accepted','','2026-12-08T05:00:00Z'),
  (4,3,'visit','accepted','submitted','','2026-12-10T04:00:00Z'),
  (4,1,'confirm','submitted','closed','','2026-12-10T05:00:00Z'),
  (5,5,'create',NULL,'pending','','2026-12-12T06:00:00Z');
