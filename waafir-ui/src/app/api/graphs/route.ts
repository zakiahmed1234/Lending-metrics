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
  
  const bucket = process.env.PARQUET_AWS_STORAGE_BUCKET || 'zakis-parquet-storage';
  const graphs_path = `reporting/plotly_graphs/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/graphs.json`;
  
  // Use boto3 to read the JSON file from S3
  const pythonCommand = `import boto3, os, json; s3 = boto3.client('s3', endpoint_url=os.getenv('AWS_ENDPOINT_URL')); obj = s3.get_object(Bucket='${bucket}', Key='${graphs_path}'); print(obj['Body'].read().decode('utf-8'))`;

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
    console.error('Error fetching graphs:', error);
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
