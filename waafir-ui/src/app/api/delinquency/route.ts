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
  
  const bucket = process.env.PARQUET_AWS_STORAGE_BUCKET || 'dev-demo-parquet-storage';
  const analytics_path = `analytics/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/loan_state.parquet`;
  const reporting_path = `reporting/risk_metrics/instalment_delinquency/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/`;

  // Join loan_state with instalment_delinquency to get DPD per period
  const pythonCommand = `
import awswrangler as wr, pandas as pd, json; 
try:
    df_state = wr.s3.read_parquet('s3://${bucket}/${analytics_path}');
    df_delinq = wr.s3.read_parquet('s3://${bucket}/${reporting_path}');
    
    # Convert dates to ensure matching (they might be different formats)
    df_state['period_start'] = pd.to_datetime(df_state['period_start'])
    df_delinq['scheduled_instalment_date'] = pd.to_datetime(df_delinq['scheduled_instalment_date'])
    
    # Join on loan_id and date
    # Note: We use a merge with a tolerance or just exact match if they align
    res = pd.merge(
        df_state[['loan_id', 'period_number', 'period_start']], 
        df_delinq[['loan_id', 'scheduled_instalment_date', 'days_past_due', 'dpd_category']], 
        left_on=['loan_id', 'period_start'], 
        right_on=['loan_id', 'scheduled_instalment_date'],
        how='left'
    )
    
    # Fill NaN for days_past_due with 0
    res['days_past_due'] = res['days_past_due'].fillna(0)
    res['dpd_category'] = res['dpd_category'].fillna('current')
    
    print(res.to_json(orient='records'))
except Exception as e:
    print(json.dumps({"error": str(e)}))
`;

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
