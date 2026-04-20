import { NextRequest, NextResponse } from 'next/server';
import { S3Client, GetObjectCommand } from "@aws-sdk/client-s3";

export async function GET(req: NextRequest) {
  const lender_id = req.nextUrl.searchParams.get('lender_id');
  if (!lender_id) {
    return NextResponse.json({ error: 'No lender_id provided' }, { status: 400 });
  }

  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  
  const bucket = process.env.NEXT_PUBLIC_PARQUET_AWS_STORAGE_BUCKET || 'zakis-parquet-storage';
  const graphs_path = `reporting/plotly_graphs/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/graphs.json`;
  
  const s3Client = new S3Client({
    region: process.env.NEXT_PUBLIC_AWS_REGION || 'eu-west-2',
    endpoint: process.env.NEXT_PUBLIC_AWS_ENDPOINT_URL || 'http://localhost:9000',
    forcePathStyle: true,
    credentials: {
      accessKeyId: process.env.NEXT_PUBLIC_AWS_ACCESS_KEY_ID || 'admin',
      secretAccessKey: process.env.NEXT_PUBLIC_AWS_SECRET_ACCESS_KEY || 'password123',
    },
  });

  try {
    const command = new GetObjectCommand({
      Bucket: bucket,
      Key: graphs_path,
    });

    const response = await s3Client.send(command);
    const bodyContents = await response.Body?.transformToString();

    if (!bodyContents) {
      throw new Error("Empty body in S3 response");
    }

    try {
      const data = JSON.parse(bodyContents);
      return NextResponse.json(data);
    } catch (e) {
      return NextResponse.json({ error: "Failed to parse JSON from S3", output: bodyContents.substring(0, 100) }, { status: 500 });
    }
  } catch (error: any) {
    console.error('Error fetching graphs from S3:', error);
    return NextResponse.json({ error: error.message, path: graphs_path }, { status: 500 });
  }
}
