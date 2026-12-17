"""Sample system/process-tree resources. No unsupported thermal values are invented."""
import os
from pathlib import Path
import shutil
from time import monotonic
import psutil
from .configuration import ResourceConfig
from ktp_extractor.utils.sensors import HardwareSensors


class ResourceMonitor:
    def __init__(self,output: Path,config: ResourceConfig,clock=monotonic):
        self.output=output;self.config=config;self.clock=clock;self.last_at=None
        self.peak_rss=0;self.cpu_sum=0.;self.cpu_count=0;self.peak_cpu=None;self.minimum_available=None
        self.first_rss=None;self.last_rss=None;self.samples=0;self.children_observable=True
        self.sensors=HardwareSensors();self.peak_temperature=None
        self.last_sensors={'temperature_celsius':None,'fan_speeds_rpm':None}
        psutil.cpu_percent(None)

    def sample(self,active_workers: int = 0,force: bool = False) -> dict | None:
        now=self.clock()
        if not force and self.last_at is not None and now-self.last_at<self.config.monitoring_interval_seconds:return None
        memory=psutil.virtual_memory();cpu=psutil.cpu_percent(None) if self.last_at is not None else None
        self.last_at=now;root=psutil.Process(os.getpid());children=[]
        try:children=root.children(recursive=True)
        except (psutil.Error,OSError):self.children_observable=False
        root_rss=None;child_rss=0
        for index,process in enumerate([root]+children):
            try:
                value=process.memory_info().rss
                if index==0:root_rss=value
                else:child_rss+=value
            except (psutil.Error,OSError):self.children_observable=False
        rss=(root_rss or 0)+child_rss
        self.samples+=1;self.peak_rss=max(self.peak_rss,rss)
        if self.first_rss is None:self.first_rss=rss
        self.last_rss=rss
        self.minimum_available=memory.available if self.minimum_available is None else min(self.minimum_available,memory.available)
        if cpu is not None:
            self.cpu_sum+=cpu;self.cpu_count+=1;self.peak_cpu=cpu if self.peak_cpu is None else max(self.peak_cpu,cpu)
        self.last_sensors=self.sensors.sample()
        temperature=self.last_sensors['temperature_celsius']
        if temperature is not None:
            self.peak_temperature=temperature if self.peak_temperature is None else max(self.peak_temperature,temperature)
        return {"monotonic_seconds":now,"total_memory_bytes":memory.total,"available_memory_bytes":memory.available,
                "system_memory_percent":memory.percent,"system_cpu_percent":cpu,
                "coordinator_rss_bytes":root_rss,"child_rss_bytes":child_rss,"application_rss_bytes":rss,
                "child_processes_observable":self.children_observable,"active_workers":active_workers,
                "free_disk_bytes":shutil.disk_usage(self.output).free,**self.last_sensors,"thermal_pressure":None}

    def summary(self) -> dict:
        return {"sample_count":self.samples,"peak_application_rss_bytes":self.peak_rss,
                "average_system_cpu_percent":self.cpu_sum/self.cpu_count if self.cpu_count else None,
                "peak_system_cpu_percent":self.peak_cpu,"minimum_available_memory_bytes":self.minimum_available,
                "first_application_rss_bytes":self.first_rss,"last_application_rss_bytes":self.last_rss,
                "child_processes_observable":self.children_observable,**self.last_sensors,
                "peak_temperature_celsius":self.peak_temperature,"thermal_pressure":None}


class ResourceGuard:
    def __init__(self,config: ResourceConfig,clock=monotonic):
        self.config=config;self.clock=clock;self.paused=False;self.paused_at=None;self.pause_count=0

    def update(self,sample: dict) -> str:
        if sample["free_disk_bytes"]<self.config.minimum_free_disk_mb*1024**2:return "DISK_SPACE_LOW"
        used=sample["system_memory_percent"]
        if self.paused:
            if used<=self.config.memory_resume_percent:
                self.paused=False;self.paused_at=None;return "RESUMED"
            if self.clock()-self.paused_at>self.config.maximum_pause_seconds:return "RESOURCE_PAUSE_TIMEOUT"
            return "PAUSED"
        if used>=self.config.memory_pause_percent:
            self.paused=True;self.paused_at=self.clock();self.pause_count+=1;return "PAUSED"
        return "WARNING" if used>=self.config.memory_warning_percent else "NORMAL"
