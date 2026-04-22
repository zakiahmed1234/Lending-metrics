import { NextRequest, NextResponse } from 'next/server';
import { exec } from 'child_process';
import { promisify } from 'util';

const execPromise = promisify(exec);

export async function GET(req: NextRequest) {
  const lender_id = req.nextUrl.searchParams.get('lender_id');
  if (!lender_id) {
    return NextResponse.json({ error: 'No lender_id provided' }, { status: 400 });
  }

  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  
  // MATCHES ATHENA DDL: lender_id -> year -> month -> day
  const parquet_path = `analytics/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/loan_state.parquet`;
  const bucket = process.env.PARQUET_AWS_STORAGE_BUCKET || 'dev-demo-parquet-storage';
  
  // USE AWSWRANGLER AS IT IS ALREADY IN THE CONTAINER
  const pythonCommand = `import awswrangler as wr, json; df = wr.s3.read_parquet('s3://${bucket}/${parquet_path}'); print(df.to_json(orient='records'))`;

  try {
    const { stdout, stderr } = await execPromise(`docker exec demo-api python -c "${pythonCommand}"`);
    
    if (stderr && !stdout) {
      return NextResponse.json({ error: stderr }, { status: 500 });
    }

    try {
      const data = JSON.parse(stdout);
      return NextResponse.json(data);
    } catch (e) {
      return NextResponse.json({ error: "Failed to parse Python output", output: stdout }, { status: 500 });
    }
  } catch (error: any) {
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
