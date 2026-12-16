const { neon } = require('@neondatabase/serverless');
const { timingSafeEqual,createHmac }=require('node:crypto');
module.exports=async(req,res)=>{
 res.setHeader('Cache-Control','private, no-store');
 res.setHeader('Referrer-Policy','no-referrer');
 const fail=status=>res.status(status).json({ok:false});
 if(req.method!=='POST')return fail(405);
 if(!req.headers['content-type']?.startsWith('application/json') || (req.headers.origin && req.headers.origin!=='https://'+req.headers.host))return fail(403);
 const {key,pin}=req.body||{};
 if(!['reservas','porta'].includes(key)||typeof pin!=='string'||!/^\d{4}$/.test(pin))return fail(400);
 try{
 const cfg=JSON.parse(process.env.PRIVATE_SHEET_ACCESS);
 if(!/^\d{4}$/.test(cfg.pin)||!cfg[key])return fail(503);
 const sql=neon(process.env.DATABASE_URL);
 const ip=(req.headers['x-vercel-forwarded-for']||req.headers['x-forwarded-for']||'unknown').split(',')[0].trim();
 const id=createHmac('sha256',process.env.PRIVATE_SHEET_ACCESS).update(ip).digest('hex');
 const valid=timingSafeEqual(Buffer.from(pin),Buffer.from(cfg.pin));
 await sql`CREATE TABLE IF NOT EXISTS public.dashboard_sheet_limits (bucket text PRIMARY KEY, hits integer NOT NULL, until_at timestamptz NOT NULL)`;
 const check=(bucket,limit)=>sql`INSERT INTO public.dashboard_sheet_limits AS l VALUES (${bucket},${valid?0:1},now()+interval '15 minutes')
 ON CONFLICT(bucket) DO UPDATE SET hits=(CASE WHEN l.until_at<=now() THEN 0 ELSE l.hits END)+excluded.hits,
 until_at=CASE WHEN l.until_at<=now() THEN excluded.until_at ELSE l.until_at END
 WHERE l.until_at<=now() OR l.hits<${limit} RETURNING hits`;
 const [local,global]=await sql.transaction([check(id,5),check('all',60),sql`DELETE FROM public.dashboard_sheet_limits WHERE until_at<now()-interval '1 day'`]);
 if(!local.length||!global.length)return fail(429);
 if(!valid)return fail(401);
 return res.status(200).json({url:'https://docs.google.com/spreadsheets/d/'+cfg[key]+'/edit?gid=0#gid=0'});
 }catch{return fail(503)}
};